# SPDX-License-Identifier: AGPL-3.0-or-later
"""`sync_fundamentals`: standardized statements and share counts per company (MD-40..44).

Tracked companies (watched symbols and S&P 500 members) are refreshed when never fetched
or older than `STALE_AFTER`, at most `MAX_PER_RUN` a day; any other company is fetched the
first time someone opens it (`fetch_one`). A new report seen by the EDGAR filing watcher
(`cerno.jobs.filings`) makes a company due at once (`REPORT_DUE`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from cerno.fundamentals.concept_map import concept_map
from cerno.fundamentals.standardize import standardize
from cerno.fundamentals.store import write_fundamentals, write_overlay
from cerno.plugin_sdk import NotFoundError
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import (
    FundamentalFact,
    FundamentalsRequest,
    PeriodType,
    SymbolRequest,
)
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, Routed
from cerno.reference.lists import SP500
from cerno.storage.duck import DuckDB

STALE_AFTER = timedelta(days=30)
MAX_PER_RUN = 150
"""SEC company-facts documents are 1-10 MB each: ~500 S&P companies take a few days."""
PROVIDERS = ("sec_edgar", "demo")
"""Providers of as-reported XBRL facts, in the order to ask them."""
OVERLAY_PROVIDERS = ("fmp", "alphavantage")
"""Standardized statements that fill gaps in filings (MD-41). Free tiers are small (FMP
~250 calls/day; one company costs 5), so only watched companies get them."""
OVERLAY_PER_RUN = 10
REPORT_RECHECK = timedelta(hours=2)
"""SEC's XBRL data can lag a filing by a little: if the fetch right after a report didn't
include it, fetch once more this long after the report (never more, e.g. amendments that
carry no financial data)."""

_RECHECK = f"INTERVAL {int(REPORT_RECHECK.total_seconds())} SECOND"
REPORT_DUE = (
    "(i.report_at IS NOT NULL AND i.fundamentals_at IS NOT NULL AND ("  # noqa: S608 - constants
    "i.fundamentals_at < i.report_at OR ("
    f"i.fundamentals_at < i.report_at + {_RECHECK} AND ? >= i.report_at + {_RECHECK} "
    "AND NOT EXISTS (SELECT 1 FROM fundamental_fact f "
    "WHERE f.issuer_id = i.id AND f.accession = i.report_accession))))"
)
"""Fetched before, and a newer report was filed since (one `?`: now). Never-fetched companies
are due anyway."""


@dataclass(frozen=True, slots=True)
class Company:
    issuer_id: str
    ticker: str


def pending(
    duck: DuckDB,
    now: datetime,
    *,
    watched: Sequence[str] = (),
    limit: int = MAX_PER_RUN,
    reports_only: bool = False,
) -> tuple[list[Company], int]:
    """Tracked companies due a fetch, watched first, then those with new reports, and how
    many are due in total. `reports_only`: just those with new reports (the watcher)."""
    when = (
        REPORT_DUE
        if reports_only
        else f"(i.fundamentals_at IS NULL OR i.fundamentals_at < ? OR {REPORT_DUE})"
    )
    due = (
        "FROM issuer i JOIN security s ON s.issuer_id = i.id AND s.active "
        "AND coalesce(s.type, '') <> 'etf' "
        "LEFT JOIN index_member m ON m.security_id = s.id AND m.index_id = ? "
        "AND m.valid_to IS NULL "
        f"WHERE {when} "
        "AND (m.security_id IS NOT NULL OR list_contains(?, s.ticker)) "
    )
    params = [SP500, *([] if reports_only else [now - STALE_AFTER]), now, list(watched)]
    with duck.cursor() as cur:
        total = cur.execute(f"SELECT count(DISTINCT i.id) {due}", params).fetchone()
        rows = cur.execute(
            "SELECT i.id, first(s.ticker ORDER BY length(s.ticker), s.ticker) AS ticker, "
            "max(CASE WHEN list_contains(?, s.ticker) THEN 1 ELSE 0 END) AS watched "
            f"{due}"
            "GROUP BY i.id "
            "ORDER BY watched DESC, any_value(i.report_at > i.fundamentals_at) DESC NULLS LAST, "
            "any_value(i.fundamentals_at) NULLS FIRST, ticker LIMIT ?",
            [list(watched), *params, limit],
        ).fetchall()
    return [Company(str(r[0]), str(r[1])) for r in rows], int(total[0]) if total else 0


def report_due(duck: DuckDB, issuer_id: str, now: datetime) -> bool:
    """A company's stored statements predate its newest report (see `REPORT_DUE`)."""
    with duck.cursor() as cur:
        row = cur.execute(
            f"SELECT {REPORT_DUE} FROM issuer i WHERE i.id = ?",  # noqa: S608 - constant
            [now, issuer_id],
        ).fetchone()
    return bool(row and row[0])


async def fetch_one(
    layer: ProviderLayer, duck: DuckDB, company: Company, now: datetime
) -> tuple[str, int] | None:
    """Fetch, standardize and store one company. Returns (provider, values stored), or None
    when no provider has facts for it (remembered until stale). Raises
    `AllProvidersFailedError` / `MissingCapabilityError` for the caller to handle."""
    try:
        routed = await layer.router.call(
            Capability.FUNDAMENTALS_FACTS_ASREPORTED,
            FundamentalsRequest(symbol=company.ticker),
            providers=PROVIDERS,
            use_cache=False,  # stored here, point-in-time; no second copy in the cache
        )
    except NotFoundError:
        await asyncio.to_thread(write_fundamentals, duck, company.issuer_id, "", [], [], now)
        return None
    raw: list[FundamentalFact] = routed.data
    facts = await asyncio.to_thread(standardize, raw, concept_map())
    try:
        shares = await layer.router.call(
            Capability.FUNDAMENTALS_SHARES,
            SymbolRequest(symbol=company.ticker),
            providers=(routed.provider,),
            use_cache=False,
        )
        share_rows = list(shares.data)
    except (NotFoundError, AllProvidersFailedError):
        share_rows = []  # statements are still worth keeping
    await asyncio.to_thread(
        write_fundamentals, duck, company.issuer_id, routed.provider, facts, share_rows, now
    )
    return routed.provider, len(facts)


def overlay_pending(
    duck: DuckDB, now: datetime, watched: Sequence[str], limit: int = OVERLAY_PER_RUN
) -> list[Company]:
    """Watched companies whose gap-filling statements are missing or stale."""
    if not watched:
        return []
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT i.id, first(s.ticker ORDER BY length(s.ticker), s.ticker) AS ticker "
            "FROM issuer i JOIN security s ON s.issuer_id = i.id AND s.active "
            "AND coalesce(s.type, '') <> 'etf' "
            "WHERE list_contains(?, s.ticker) AND (i.overlay_at IS NULL OR i.overlay_at < ?) "
            "GROUP BY i.id ORDER BY any_value(i.overlay_at) NULLS FIRST, ticker LIMIT ?",
            [list(watched), now - STALE_AFTER, limit],
        ).fetchall()
    return [Company(str(r[0]), str(r[1])) for r in rows]


async def overlay_one(
    layer: ProviderLayer, duck: DuckDB, company: Company, now: datetime
) -> dict[str, int]:
    """Annual statements with balance sheets, plus quarters, from the first overlay provider
    that answers; returns values stored per provider. Raises `AllProvidersFailedError`
    (e.g. out of budget) before anything is written.

    `period=None` is everything one request type gives (FMP: annual and balance sheets;
    Alpha Vantage: annual and quarterly); quarters are asked for only if still missing."""
    by_provider: dict[str, list[FundamentalFact]] = {}
    routed: Routed[Any] | None
    try:
        routed = await layer.router.call(
            Capability.FUNDAMENTALS_STATEMENTS,
            FundamentalsRequest(symbol=company.ticker),
            providers=OVERLAY_PROVIDERS,
            use_cache=False,
        )
    except NotFoundError:
        routed = None  # nothing to add; remembered until stale
    if routed is not None:
        by_provider[routed.provider] = list(routed.data)
        if not any(f.period_type is PeriodType.QUARTERLY for f in routed.data):
            try:
                quarters = await layer.router.call(
                    Capability.FUNDAMENTALS_STATEMENTS,
                    FundamentalsRequest(symbol=company.ticker, period=PeriodType.QUARTERLY),
                    providers=(routed.provider,),
                    use_cache=False,
                )
                by_provider[routed.provider] += quarters.data
            except (NotFoundError, AllProvidersFailedError):
                pass  # FMP's free plan has no quarters; keep the annual statements
    cmap = concept_map()
    facts = {p: await asyncio.to_thread(standardize, raw, cmap) for p, raw in by_provider.items()}
    await asyncio.to_thread(write_overlay, duck, company.issuer_id, facts, now)
    return {p: len(f) for p, f in facts.items()}
