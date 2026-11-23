# SPDX-License-Identifier: AGPL-3.0-or-later
"""`sync_fundamentals`: standardized statements and share counts per company (MD-40..44).

Tracked companies (watched symbols and S&P 500 members) are refreshed when never fetched
or older than `STALE_AFTER`, at most `MAX_PER_RUN` a day; any other company is fetched the
first time someone opens it (`fetch_one`). Until the EDGAR filing watcher (P1-03d) triggers
refreshes on new filings, staleness is what picks up new 10-Qs.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from cerno.fundamentals.concept_map import concept_map
from cerno.fundamentals.standardize import standardize
from cerno.fundamentals.store import write_fundamentals
from cerno.plugin_sdk import NotFoundError
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import FundamentalFact, FundamentalsRequest, SymbolRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError
from cerno.reference.lists import SP500
from cerno.storage.duck import DuckDB

STALE_AFTER = timedelta(days=30)
MAX_PER_RUN = 150
"""SEC company-facts documents are 1-10 MB each: ~500 S&P companies take a few days."""
PROVIDERS = ("sec_edgar", "demo")
"""Providers of as-reported XBRL facts, in the order to ask them."""


@dataclass(frozen=True, slots=True)
class Company:
    issuer_id: str
    ticker: str


def pending(
    duck: DuckDB, now: datetime, *, watched: Sequence[str] = (), limit: int = MAX_PER_RUN
) -> tuple[list[Company], int]:
    """Tracked companies due a fetch, watched first, and how many are due in total."""
    due = (
        "FROM issuer i JOIN security s ON s.issuer_id = i.id AND s.active "
        "AND coalesce(s.type, '') <> 'etf' "
        "LEFT JOIN index_member m ON m.security_id = s.id AND m.index_id = ? "
        "AND m.valid_to IS NULL "
        "WHERE (i.fundamentals_at IS NULL OR i.fundamentals_at < ?) "
        "AND (m.security_id IS NOT NULL OR list_contains(?, s.ticker)) "
    )
    params = [SP500, now - STALE_AFTER, list(watched)]
    with duck.cursor() as cur:
        total = cur.execute(f"SELECT count(DISTINCT i.id) {due}", params).fetchone()
        rows = cur.execute(
            "SELECT i.id, first(s.ticker ORDER BY length(s.ticker), s.ticker) AS ticker, "
            "max(CASE WHEN list_contains(?, s.ticker) THEN 1 ELSE 0 END) AS watched "
            f"{due}"
            "GROUP BY i.id "
            "ORDER BY watched DESC, any_value(i.fundamentals_at) NULLS FIRST, ticker LIMIT ?",
            [list(watched), *params, limit],
        ).fetchall()
    return [Company(str(r[0]), str(r[1])) for r in rows], int(total[0]) if total else 0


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
