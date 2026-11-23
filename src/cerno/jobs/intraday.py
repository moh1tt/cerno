# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetching 1-minute bars into the rolling window (MD-5, MD-31).

On open, the newest minutes since the last stored one (at most `FAST_PATH`); in the evening
job, the same for watched symbols, then older chunks until the window is covered, then
minutes older than the window are dropped. Simulated demo minutes are never stored: the demo
provider replays a session around the current time, which the API serves directly.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import datetime, timedelta

from cerno.bars.intraday import clear, state, write_minutes
from cerno.jobs.bars import DEMO, Listing, route, sources
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.errors import NotFoundError
from cerno.plugin_sdk.schemas import Bar, IntradayBarsRequest
from cerno.providers import ProviderLayer
from cerno.storage.duck import DuckDB

DEFAULT_DAYS = 30
FAST_PATH = timedelta(days=5)
"""On open: the last 5 days of minutes (one call); a longer gap starts the window over."""
CHUNK = timedelta(days=7)
"""One request: ~5 sessions x 390 minutes (x ~2.5 with extended hours) stays under the
providers' 10,000-row pages."""
REFRESH = timedelta(seconds=60)
"""Opening a ticker again within a minute doesn't ask again."""


def listings(duck: DuckDB, tickers: Sequence[str]) -> list[Listing]:
    """Active listings for these tickers, in the given order."""
    if not tickers:
        return []
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT ticker, id FROM security WHERE active AND list_contains(?, ticker)",
            [list(tickers)],
        ).fetchall()
    found = {str(r[0]): str(r[1]) for r in rows}
    return [Listing(found[t], t) for t in tickers if t in found]


def stored_source(layer: ProviderLayer) -> bool:
    """Whether a real (storable) intraday provider is configured."""
    return any(pid != DEMO for pid in sources(layer, Capability.BARS_INTRADAY))


async def _request(
    layer: ProviderLayer, listing: Listing, start: datetime, end: datetime, background: bool
) -> tuple[list[Bar], str | None]:
    try:
        routed = await layer.router.call(
            Capability.BARS_INTRADAY,
            IntradayBarsRequest(symbol=listing.ticker, start=start, end=end, interval_minutes=1),
            providers=route(layer, Capability.BARS_INTRADAY, background),
            use_cache=False,
        )
    except NotFoundError:  # e.g. a weekend, or a symbol the provider doesn't carry
        return [], None
    return list(routed.data), routed.provider


async def fetch_recent(
    layer: ProviderLayer,
    duck: DuckDB,
    listing: Listing,
    now: datetime,
    days: int = DEFAULT_DAYS,
    *,
    background: bool = False,
) -> tuple[str | None, int] | None:
    """Minutes since the newest stored one, up to now. None when there is nothing to do
    (demo only, or fetched within `REFRESH`). Raises like `cerno.jobs.bars.fetch_recent`."""
    if not stored_source(layer):
        return None
    current = await asyncio.to_thread(state, duck, listing.security_id)
    if current.fetched_at is not None and now - current.fetched_at < REFRESH:
        return None
    window_start = now - timedelta(days=days)
    if current.last is not None and current.last < now - FAST_PATH:
        await asyncio.to_thread(clear, duck, listing.security_id)  # too old to bridge
        current = await asyncio.to_thread(state, duck, listing.security_id)
    newest = current.last + timedelta(minutes=1) if current.last is not None else None
    start = max(newest or now - FAST_PATH, window_start)
    if start >= now:
        return None
    bars, provider = await _request(layer, listing, start, now, background)
    written = await asyncio.to_thread(
        write_minutes, duck, listing.security_id, provider or "", bars, start, now
    )
    return provider, written


async def backfill_one(
    layer: ProviderLayer,
    duck: DuckDB,
    listing: Listing,
    now: datetime,
    days: int = DEFAULT_DAYS,
    *,
    background: bool = True,
) -> int | None:
    """One `CHUNK` older, toward the window start. None when the window is covered (or
    nothing has been fetched yet); else rows written."""
    current = await asyncio.to_thread(state, duck, listing.security_id)
    window_start = now - timedelta(days=days)
    if current.covered_from is None or current.covered_from <= window_start:
        return None
    start = max(current.covered_from - CHUNK, window_start)
    bars, provider = await _request(layer, listing, start, current.covered_from, background)
    return await asyncio.to_thread(
        write_minutes, duck, listing.security_id, provider or "", bars, start, now
    )
