# SPDX-License-Identifier: AGPL-3.0-or-later
"""`sync_bars_daily`: daily price history (MD-30, MD-32, MD-5).

- **On open** (`fetch_recent`): a ticker without bars up to the last close gets the missing
  range, at most the last `FAST_PATH` (2 years), in one call.
- **Daily job**: tracked securities (watched, S&P 500, core ETFs) are brought up to the last
  close, then their history is backfilled `CHUNK` (5 years) per call, oldest last, until the
  provider has nothing older.
- **Budgets** (`headroom`): background calls only use providers that keep `RESERVE` of every
  daily/monthly budget free, so opening a ticker never finds the budget spent by a job.

Bars are stored raw; splits and dividends are fetched alongside (`refresh_actions`) so the
split- and total-return-adjusted series can be computed on read.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from cerno.bars.store import clear, last_close, state, write_actions, write_daily
from cerno.plugin_sdk import NotFoundError, Window
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import Adjustment, Bar, BarsRequest, SymbolRangeRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.reference.lists import SP500, core_etfs
from cerno.storage.duck import DuckDB

FAST_PATH = timedelta(days=731)
CHUNK = timedelta(days=5 * 366)
HISTORY_START = date(1990, 1, 1)
"""Never ask for older bars than this."""
GAP = timedelta(days=10)
"""A backfill answer starting this much after the requested start means the provider's
history begins there: the backfill is complete."""
ACTIONS_STALE = timedelta(days=1)
RESERVE = 0.2
"""Share of each daily/monthly budget background jobs leave for interactive use."""
LONG_WINDOWS = (Window.DAY, Window.MONTH)
MAX_PER_RUN = 600
DEMO = "demo"


@dataclass(frozen=True, slots=True)
class Listing:
    security_id: str
    ticker: str


class NoHeadroomError(Exception):
    """Every provider's daily/monthly budget is down to the interactive reserve."""


def sources(layer: ProviderLayer, capability: Capability) -> list[str]:
    """Configured providers of `capability`, best first. Simulated demo data is only used
    when no real provider is configured: it must never fill gaps in real price history."""
    chain = [p.id for p in layer.router.chain(capability)]
    real = [pid for pid in chain if pid != DEMO]
    return real or chain


def real_source(layer: ProviderLayer) -> bool:
    return any(pid != DEMO for pid in sources(layer, Capability.BARS_DAILY))


def headroom(layer: ProviderLayer, capability: Capability) -> list[str]:
    """`sources` that may be used in the background: every daily/monthly window keeps more
    than `RESERVE` of its limit."""
    usable = []
    for pid in sources(layer, capability):
        windows = [u for u in layer.router.budgets.usage(pid) if u.window in LONG_WINDOWS]
        if all(u.remaining > u.limit * RESERVE for u in windows):
            usable.append(pid)
    return usable


def route(layer: ProviderLayer, capability: Capability, background: bool) -> list[str] | None:
    """`sources` for interactive calls (None when there are none: the router reports the
    missing capability); the headroom subset in the background."""
    if not background:
        return sources(layer, capability) or None
    usable = headroom(layer, capability)
    if not usable:
        if not sources(layer, capability):
            raise MissingCapabilityError(capability)
        raise NoHeadroomError(capability.value)
    return usable


def tracked(duck: DuckDB, watched: Sequence[str]) -> list[Listing]:
    """Watched symbols first, then S&P 500 members and core ETFs (active listings)."""
    etfs = [e.ticker for e in core_etfs()]
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT s.id, s.ticker, max(CASE WHEN list_contains(?, s.ticker) THEN 1 ELSE 0 END) "
            "FROM security s LEFT JOIN index_member m ON m.security_id = s.id "
            "AND m.index_id = ? AND m.valid_to IS NULL "
            "WHERE s.active AND (m.security_id IS NOT NULL OR list_contains(?, s.ticker) "
            "OR list_contains(?, s.ticker)) GROUP BY s.id, s.ticker ORDER BY 3 DESC, s.ticker",
            [list(watched), SP500, list(watched), etfs],
        ).fetchall()
    return [Listing(str(r[0]), str(r[1])) for r in rows]


_fetching: dict[str, asyncio.Lock] = {}


async def fetch_recent(
    layer: ProviderLayer,
    duck: DuckDB,
    listing: Listing,
    now: datetime,
    *,
    background: bool = False,
) -> tuple[str, int] | None:
    """Bring a security up to the last close (at most `FAST_PATH` back). Returns (provider,
    rows) or None when already current. Raises `AllProvidersFailedError`,
    `MissingCapabilityError` or (background) `NoHeadroomError`; `NotFoundError` from every
    provider means no bars exist, which is remembered until the next close.

    Callers for the same security queue (a page asks for its chart and its stats at once),
    so the second one finds the bars current instead of fetching them again."""
    lock = _fetching.setdefault(listing.security_id, asyncio.Lock())
    async with lock:
        return await _fetch_recent(layer, duck, listing, now, background=background)


async def _fetch_recent(
    layer: ProviderLayer,
    duck: DuckDB,
    listing: Listing,
    now: datetime,
    *,
    background: bool,
) -> tuple[str, int] | None:
    current = await asyncio.to_thread(state, duck, listing.security_id)
    if current.provider == DEMO and real_source(layer):
        # Simulated prices from before a real provider was added: start over with real ones.
        await asyncio.to_thread(clear, duck, listing.security_id)
        current = await asyncio.to_thread(state, duck, listing.security_id)
    end = last_close(now)
    if current.last is not None and current.last >= end:
        return None
    if current.last is None and current.fetched_at and last_close(current.fetched_at) >= end:
        return None  # asked since the last close and no provider had bars
    start = current.last + timedelta(days=1) if current.last else end - FAST_PATH
    try:
        routed = await layer.router.call(
            Capability.BARS_DAILY,
            BarsRequest(symbol=listing.ticker, start=start, end=end, adjust=Adjustment.RAW),
            providers=route(layer, Capability.BARS_DAILY, background),
            use_cache=False,  # stored here; no second copy in the response cache
        )
        bars: list[Bar] = routed.data
        provider = routed.provider
    except NotFoundError:
        bars, provider = [], current.provider or ""
    written = await asyncio.to_thread(write_daily, duck, listing.security_id, provider, bars, now)
    if current.last is None and bars and min(b.ts.date() for b in bars) > start + GAP:
        # The provider's history starts inside the fast path: nothing older to backfill.
        await asyncio.to_thread(
            write_daily, duck, listing.security_id, provider, [], now, complete=True
        )
    await refresh_actions(layer, duck, listing, now, background=background)
    return provider, written


async def backfill_one(
    layer: ProviderLayer,
    duck: DuckDB,
    listing: Listing,
    now: datetime,
    *,
    background: bool = True,
) -> int:
    """One `CHUNK` of older history; marks the security complete when the provider has no
    more. Returns rows written."""
    current = await asyncio.to_thread(state, duck, listing.security_id)
    if current.complete or current.first is None:
        return 0
    end = current.first - timedelta(days=1)
    start = max(end - CHUNK, HISTORY_START)
    try:
        routed = await layer.router.call(
            Capability.BARS_DAILY,
            BarsRequest(symbol=listing.ticker, start=start, end=end, adjust=Adjustment.RAW),
            providers=route(layer, Capability.BARS_DAILY, background),
            use_cache=False,
        )
        bars: list[Bar] = routed.data
        provider = routed.provider
    except NotFoundError:
        bars, provider = [], current.provider or ""
    done = not bars or start <= HISTORY_START or min(b.ts.date() for b in bars) > start + GAP
    return await asyncio.to_thread(
        write_daily, duck, listing.security_id, provider, bars, now, complete=done
    )


async def refresh_actions(
    layer: ProviderLayer,
    duck: DuckDB,
    listing: Listing,
    now: datetime,
    *,
    background: bool = False,
) -> bool:
    """Splits and dividends, at most daily; False when no provider has them. A provider of
    bars that isn't asked for actions (e.g. demo) leaves adjustments at 1."""
    current = await asyncio.to_thread(state, duck, listing.security_id)
    if current.actions_at is not None and now - current.actions_at < ACTIONS_STALE:
        return True
    found: dict[str, list[Any]] = {}
    source = ""
    for capability, kind in (
        (Capability.CORPORATE_SPLITS, "split"),
        (Capability.CORPORATE_DIVIDENDS, "dividend"),
    ):
        try:
            routed = await layer.router.call(
                capability,
                SymbolRangeRequest(symbol=listing.ticker),
                providers=route(layer, capability, background),
                use_cache=False,
            )
            found[kind] = list(routed.data)
            source = source or routed.provider
        except NotFoundError:
            found[kind] = []
        except (AllProvidersFailedError, MissingCapabilityError, NoHeadroomError):
            continue
    if not found:
        return False
    await asyncio.to_thread(
        write_actions, duck, listing.security_id, source, found.get("split"),
        found.get("dividend"), now,
    )  # fmt: skip
    return True
