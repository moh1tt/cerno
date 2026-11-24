# SPDX-License-Identifier: AGPL-3.0-or-later
"""Find a listing by ticker, adding it from a provider when the universe doesn't have it
yet (first open of a ticker before, or outside, the universe sync), and keep its company
profile fresh."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime

from cerno.jobs import classify
from cerno.jobs.bars import route
from cerno.jobs.fundamentals import Company, fetch_one, report_due
from cerno.jobs.universe import apply_plan, load_existing, plan_universe
from cerno.plugin_sdk import NotFoundError
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import Profile, SearchRequest, SecurityRef, SymbolRequest
from cerno.providers import ProviderLayer
from cerno.providers.builtin.sec_edgar.parse import normalize_symbol
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.reference.taxonomy import taxonomy
from cerno.storage.duck import DuckDB

log = logging.getLogger(__name__)
_adding = asyncio.Lock()  # one process: two tabs opening the same new ticker add it once


@dataclass(frozen=True, slots=True)
class Found:
    security_id: str
    ticker: str
    issuer_id: str


def lookup(duck: DuckDB, symbol: str) -> Found | None:
    """A stored listing (the active one when a ticker was reused)."""
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT id, ticker, issuer_id FROM security WHERE ticker = ? "
            "ORDER BY active DESC, listed_at DESC NULLS LAST LIMIT 1",
            [normalize_symbol(symbol)],
        ).fetchone()
    return Found(str(row[0]), str(row[1]), str(row[2])) if row else None


def add_listing(duck: DuckDB, ref: SecurityRef, today: date) -> None:
    """Store one provider listing like the universe sync would, without delisting others."""
    symbol = normalize_symbol(ref.symbol)
    existing = [e for e in load_existing(duck) if e.ticker == symbol]
    plan = plan_universe(existing, [ref.model_copy(update={"symbol": symbol})])
    plan.delisted, plan.delisting_skipped = [], 0
    apply_plan(duck, plan, today)


async def _find_ref(layer: ProviderLayer, symbol: str) -> SecurityRef | None:
    providers = route(layer, Capability.REFERENCE_SEARCH, background=False)
    routed = await layer.router.call(
        Capability.REFERENCE_SEARCH, SearchRequest(query=symbol, limit=10), providers=providers
    )
    refs: list[SecurityRef] = routed.data
    return next((r for r in refs if normalize_symbol(r.symbol) == symbol), None)


async def resolve(layer: ProviderLayer, duck: DuckDB, symbol: str, now: datetime) -> Found | None:
    """The stored listing, else one a provider knows (stored now), else None."""
    sym = normalize_symbol(symbol)
    if not sym:
        return None
    found = await asyncio.to_thread(lookup, duck, sym)
    if found:
        return found
    async with _adding:
        found = await asyncio.to_thread(lookup, duck, sym)
        if found:
            return found
        try:
            ref = await _find_ref(layer, sym)
        except (MissingCapabilityError, AllProvidersFailedError, NotFoundError) as exc:
            log.info("Could not look up %s: %s", sym, exc)
            return None
        if ref is None:
            return None
        await asyncio.to_thread(add_listing, duck, ref, now.date())
        return await asyncio.to_thread(lookup, duck, sym)


def profiled_at(duck: DuckDB, issuer_id: str) -> datetime | None:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT epoch(profiled_at) FROM issuer WHERE id = ?", [issuer_id]
        ).fetchone()

    return datetime.fromtimestamp(float(row[0]), UTC) if row and row[0] is not None else None


async def ensure_profile(layer: ProviderLayer, duck: DuckDB, found: Found, now: datetime) -> None:
    """Fetch the company profile (one call) if it was never fetched or has gone stale."""
    seen = await asyncio.to_thread(profiled_at, duck, found.issuer_id)
    if seen is not None and now - seen < classify.STALE_AFTER:
        return
    providers = route(layer, Capability.REFERENCE_PROFILE, background=False)
    try:
        routed = await layer.router.call(
            Capability.REFERENCE_PROFILE, SymbolRequest(symbol=found.ticker), providers=providers
        )
    except NotFoundError:
        await asyncio.to_thread(classify.mark_profiled, duck, [found.issuer_id], None, now)
        return
    except (MissingCapabilityError, AllProvidersFailedError) as exc:
        log.info("No profile for %s: %s", found.ticker, exc)
        return
    profile: Profile = routed.data
    await asyncio.to_thread(
        classify.write_profiles,
        duck,
        [classify.Profiled.of(found.issuer_id, profile, routed.provider)],
        taxonomy(),
        now,
    )


_fundamentals: dict[str, asyncio.Lock] = {}


def _fundamentals_state(duck: DuckDB, found: Found) -> tuple[datetime | None, bool]:
    """(last facts fetch, is an ETF)."""
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT epoch(i.fundamentals_at), coalesce(s.type, '') = 'etf' "
            "FROM security s JOIN issuer i ON i.id = s.issuer_id WHERE s.id = ?",
            [found.security_id],
        ).fetchone()
    if row is None:
        return None, False
    fetched = datetime.fromtimestamp(float(row[0]), UTC) if row[0] is not None else None
    return fetched, bool(row[1])


async def ensure_fundamentals(
    layer: ProviderLayer, duck: DuckDB, found: Found, now: datetime
) -> None:
    """Fetch a company's statements (one call) if never fetched or it has filed since.
    ETFs file no statements."""
    async with _fundamentals.setdefault(found.issuer_id, asyncio.Lock()):
        fetched, etf = await asyncio.to_thread(_fundamentals_state, duck, found)
        if etf:
            return
        if fetched is not None and not await asyncio.to_thread(
            report_due, duck, found.issuer_id, now
        ):
            return
        try:
            await fetch_one(layer, duck, Company(found.issuer_id, found.ticker), now)
        except (MissingCapabilityError, AllProvidersFailedError, NotFoundError) as exc:
            log.info("No statements for %s: %s", found.ticker, exc)
