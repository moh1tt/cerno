# SPDX-License-Identifier: AGPL-3.0-or-later
"""Real-time quotes (MD-20..23, MD-25).

The interest set is every symbol a browser subscribed to (`q:` / `b1m:` channels on `/ws`)
plus watched symbols. The first `max_ws_symbols` of it (open views first) stream from the
best `quotes.stream` provider; the rest, or everything when no stream is available, is
polled with `quotes.snapshot` at an interval that keeps polling within half of each budget
window. Every update lands in the last-state cache and is published to `q:SYMBOL` at most
`MAX_RATE` times a second; ticks also build the current minute's bar for `b1m:SYMBOL`.

Simulated demo quotes are used only when no real provider offers quotes at all.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from cerno.market.calendar import MarketState, previous_session
from cerno.market.calendar import status as market_status
from cerno.plugin_sdk import Latency, NotFoundError, ProviderError, Window
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import Quote, QuotesRequest, StreamRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.storage.duck import DuckDB

log = logging.getLogger(__name__)

DEMO = "demo"
MAX_RATE = 10
"""Updates per second per symbol sent to browsers (MD-22)."""
FLUSH = 1 / MAX_RATE
RECONFIGURE = 1.0
"""Seconds between interest-set checks."""
WATCHED_TTL = timedelta(seconds=60)
POLL_SHARE = 0.25
"""Polling may use at most this share of each budget window (the rest stays for prices,
fundamentals and opening tickers)."""
MIN_POLL = 60
CLOSED_POLL = 15 * 60
"""Outside trading hours one snapshot every 15 minutes is enough."""
SNAPSHOT_BATCH = 100
STREAM_BACKOFF = (1, 2, 5, 10, 30, 60)
STREAM_GIVE_UP = 3
"""Consecutive stream failures before falling back to polling (retried every few minutes)."""
STREAM_RETRY = timedelta(minutes=5)
WINDOW_SECONDS = {
    Window.SECOND: 1, Window.MINUTE: 60, Window.HOUR: 3600, Window.DAY: 86400,
    Window.MONTH: 30 * 86400,
}  # fmt: skip


class QuoteMode(StrEnum):
    LIVE = "live"
    DELAYED = "delayed"
    POLLING = "polling"
    DEMO = "demo"


@dataclass(frozen=True, slots=True)
class LiveBar:
    t: datetime
    o: float
    h: float
    l: float  # noqa: E741 - OHLC convention
    c: float
    v: float


@dataclass(frozen=True, slots=True)
class QuoteState:
    """Last known state of a symbol (MD-21)."""

    symbol: str
    last: float
    ts: datetime
    provider: str
    mode: QuoteMode
    badge: str
    bid: float | None = None
    ask: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    prev_close: float | None = None
    volume: float | None = None
    venue: str | None = None

    @property
    def change(self) -> float | None:
        return self.last - self.prev_close if self.prev_close else None

    @property
    def change_pct(self) -> float | None:
        return self.last / self.prev_close - 1 if self.prev_close else None

    def to_json(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol, "last": self.last, "ts": self.ts.isoformat(),
            "bid": self.bid, "ask": self.ask, "open": self.open, "high": self.high,
            "low": self.low, "prev_close": self.prev_close, "volume": self.volume,
            "change": self.change, "change_pct": self.change_pct, "provider": self.provider,
            "mode": self.mode.value, "badge": self.badge, "venue": self.venue,
        }  # fmt: skip


@dataclass(slots=True)
class FeedStatus:
    """What the quote service is doing, for the status bar."""

    mode: QuoteMode | None = None
    provider: str | None = None
    streamed: list[str] = field(default_factory=list)
    polled: list[str] = field(default_factory=list)
    poll_seconds: int | None = None
    poll_provider: str | None = None
    error: str | None = None


def poll_interval(
    limits: Iterable[tuple[Window, int]], calls_per_poll: int, *, floor: int = MIN_POLL
) -> int:
    """Seconds between polls so that polling uses at most `POLL_SHARE` of every window."""
    seconds = float(floor)
    for window, limit in limits:
        allowed = max(1.0, limit * POLL_SHARE)
        seconds = max(seconds, WINDOW_SECONDS[window] * calls_per_poll / allowed)
    return math.ceil(seconds)


def badge(mode: QuoteMode, venue: str | None = None, poll_seconds: int | None = None) -> str:
    """User-facing freshness label (MD-23)."""
    match mode:
        case QuoteMode.DEMO:
            return "Demo"
        case QuoteMode.LIVE:
            return f"Live ({venue})" if venue else "Live"
        case QuoteMode.DELAYED:
            return "Delayed ~15m"
        case QuoteMode.POLLING:
            secs = poll_seconds or MIN_POLL
            return f"Polling {secs}s" if secs < 120 else f"Polling {round(secs / 60)}m"


def prev_close(duck: DuckDB, symbol: str, today: date) -> float | None:
    """Raw close of the last session before `today`, from stored daily bars."""
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT b.c FROM bar_1d b JOIN security s ON s.id = b.security_id "
            "WHERE s.ticker = ? AND b.date <= ? ORDER BY s.active DESC, b.date DESC LIMIT 1",
            [symbol, previous_session(today)],
        ).fetchone()
    return float(row[0]) if row else None


class QuoteService:
    def __init__(
        self,
        layer: ProviderLayer,
        publish: Callable[[str, Any], Any],
        subscribed: Callable[[], set[str]],
        watched: Callable[[], Sequence[str]],
        duck: DuckDB | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.layer = layer
        self._publish = publish
        self._subscribed = subscribed
        self._watched = watched
        self.duck = duck
        self.clock = clock
        self.cache: dict[str, QuoteState] = {}
        self.bars: dict[str, LiveBar] = {}
        self.status = FeedStatus()
        self._volume: dict[str, float] = {}
        self._dirty: set[str] = set()
        self._prev: dict[tuple[str, date], float | None] = {}
        self._watched_cache: tuple[datetime, list[str]] | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._stream_task: asyncio.Task[None] | None = None
        self._poll_task: asyncio.Task[None] | None = None
        self._plan: tuple[str | None, tuple[str, ...], tuple[str, ...]] = (None, (), ())
        self._stream_failures = 0
        self._stream_down_until: datetime | None = None

    # --- lifecycle --------------------------------------------------------------------

    def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._reconfigure_loop(), name="quotes-plan"),
            asyncio.create_task(self._flush_loop(), name="quotes-flush"),
        ]

    async def stop(self) -> None:
        tasks = [*self._tasks, self._stream_task, self._poll_task]
        for task in tasks:
            if task is not None:
                task.cancel()
        for task in tasks:
            if task is not None:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        self._tasks, self._stream_task, self._poll_task = [], None, None

    # --- providers --------------------------------------------------------------------

    def sources(self, capability: Capability) -> list[str]:
        """Configured providers of `capability`; demo only when no real provider offers
        any quotes (real and simulated prices never mix)."""
        chain = [p.id for p in self.layer.router.chain(capability)]
        real = any(
            p.id != DEMO
            for cap in (Capability.QUOTES_STREAM, Capability.QUOTES_SNAPSHOT)
            for p in self.layer.router.chain(cap)
        )
        return [pid for pid in chain if pid != DEMO] if real else chain

    def _mode(self, provider: str, capability: Capability) -> QuoteMode:
        if provider == DEMO:
            return QuoteMode.DEMO
        cls = self.layer.registry.classes.get(provider)
        spec = cls.capabilities.get(capability) if cls else None
        if capability is Capability.QUOTES_SNAPSHOT:
            return QuoteMode.POLLING
        return (
            QuoteMode.LIVE if spec is None or spec.latency is Latency.REALTIME
            else QuoteMode.DELAYED
        )  # fmt: skip

    def _stream_limit(self, provider: str) -> int:
        cls = self.layer.registry.classes.get(provider)
        spec = cls.capabilities.get(Capability.QUOTES_STREAM) if cls else None
        return spec.max_ws_symbols if spec and spec.max_ws_symbols else 50

    # --- interest set -----------------------------------------------------------------

    def interest(self) -> list[str]:
        """Subscribed symbols (open views) first, then watched ones."""
        now = self.clock()
        if self._watched_cache is None or now - self._watched_cache[0] > WATCHED_TTL:
            try:
                self._watched_cache = (now, list(self._watched()))
            except Exception:  # storage hiccup: keep the last list
                log.exception("Could not read watched symbols")
                self._watched_cache = (now, self._watched_cache[1] if self._watched_cache else [])
        subscribed = sorted({ch.split(":", 1)[1] for ch in self._subscribed()
                             if ch.startswith(("q:", "b1m:"))})  # fmt: skip
        return list(dict.fromkeys([*subscribed, *self._watched_cache[1]]))

    def plan(self, symbols: Sequence[str]) -> tuple[str | None, tuple[str, ...], tuple[str, ...]]:
        """(stream provider, streamed symbols, polled symbols)."""
        if not symbols:
            return None, (), ()
        now = self.clock()
        streamers = self.sources(Capability.QUOTES_STREAM)
        if streamers and (self._stream_down_until is None or now >= self._stream_down_until):
            pid = streamers[0]
            limit = self._stream_limit(pid)
            return pid, tuple(symbols[:limit]), tuple(symbols[limit:])
        return None, (), tuple(symbols)

    async def _reconfigure_loop(self) -> None:
        while True:
            try:
                self.reconfigure()
            except Exception:
                log.exception("Quote plan failed")
            await asyncio.sleep(RECONFIGURE)

    def reconfigure(self) -> None:
        planned = self.plan(self.interest())
        if planned == self._plan:
            return
        provider, streamed, polled = planned
        if (provider, streamed) != self._plan[:2]:
            if self._stream_task is not None:
                self._stream_task.cancel()
            self._stream_task = (
                asyncio.create_task(self._stream(provider, list(streamed)), name="quotes-stream")
                if provider and streamed
                else None
            )
        if polled != self._plan[2]:
            if self._poll_task is not None:
                self._poll_task.cancel()
            self._poll_task = (
                asyncio.create_task(self._poll(list(polled)), name="quotes-poll")
                if polled
                else None
            )
        self._plan = planned
        self.status.provider = provider
        self.status.streamed = list(streamed)
        self.status.polled = list(polled)
        if provider:
            self.status.mode = self._mode(provider, Capability.QUOTES_STREAM)
        elif polled:
            pollers = self.sources(Capability.QUOTES_SNAPSHOT)
            self.status.mode = (
                QuoteMode.DEMO if pollers[:1] == [DEMO] else QuoteMode.POLLING if pollers else None
            )
        else:
            self.status.mode = None

    # --- stream & poll ----------------------------------------------------------------

    async def _stream(self, provider: str, symbols: list[str]) -> None:
        attempt = 0
        while True:
            try:
                chosen, stream = await self.layer.router.stream(
                    Capability.QUOTES_STREAM, StreamRequest(symbols=symbols), providers=[provider]
                )
                mode = self._mode(chosen.id, Capability.QUOTES_STREAM)
                async for quote in stream:
                    attempt = 0
                    self._stream_failures = 0
                    self.status.error = None
                    self.ingest(quote, chosen.id, mode)
                raise ProviderError("stream ended")
            except asyncio.CancelledError:
                raise
            except (ProviderError, MissingCapabilityError) as exc:
                self._stream_failures += 1
                self.status.error = str(exc)
                log.warning("Quote stream from %s failed: %s", provider, exc)
                if self._stream_failures >= STREAM_GIVE_UP:
                    # Poll everything for a while, then try the stream again.
                    self._stream_down_until = self.clock() + STREAM_RETRY
                    self._stream_failures = 0
                    return
            except Exception:
                log.exception("Quote stream from %s crashed", provider)
                self._stream_failures += 1
            await asyncio.sleep(STREAM_BACKOFF[min(attempt, len(STREAM_BACKOFF) - 1)])
            attempt += 1

    def interval(self, provider: str, n_symbols: int) -> int:
        calls = max(1, math.ceil(n_symbols / SNAPSHOT_BATCH))
        cls = self.layer.registry.classes.get(provider)
        limits = [(r.per, r.calls) for r in (cls.rate_limits if cls else ())]
        if provider == DEMO:
            return 5
        seconds = poll_interval(limits, calls)
        if market_status(self.clock()).state is MarketState.CLOSED:
            seconds = max(seconds, CLOSED_POLL)
        return seconds

    async def _poll(self, symbols: list[str]) -> None:
        while True:
            pollers = self.sources(Capability.QUOTES_SNAPSHOT)
            if not pollers:
                self.status.poll_provider = self.status.poll_seconds = None
                await asyncio.sleep(MIN_POLL)
                continue
            seconds = self.interval(pollers[0], len(symbols))
            self.status.poll_provider, self.status.poll_seconds = pollers[0], seconds
            await self.snapshot(symbols, providers=pollers, background=True)
            await asyncio.sleep(seconds)

    async def snapshot(
        self,
        symbols: Sequence[str],
        *,
        providers: list[str] | None = None,
        background: bool = False,
    ) -> list[QuoteState]:
        """Fetch quotes now (batched); returns the cached states that exist afterwards."""
        providers = providers if providers is not None else self.sources(Capability.QUOTES_SNAPSHOT)
        wanted = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
        for start in range(0, len(wanted), SNAPSHOT_BATCH):
            chunk = wanted[start : start + SNAPSHOT_BATCH]
            try:
                routed = await self.layer.router.call(
                    Capability.QUOTES_SNAPSHOT,
                    QuotesRequest(symbols=chunk),
                    providers=providers or None,
                    use_cache=False,
                )
            except (AllProvidersFailedError, MissingCapabilityError, NotFoundError) as exc:
                # NotFound: no provider knows any symbol in this batch.
                if background:
                    log.info("Quote poll failed: %s", exc)
                continue
            mode = self._mode(routed.provider, Capability.QUOTES_SNAPSHOT)
            seconds = self.interval(routed.provider, len(wanted))
            for quote in routed.data:
                self.ingest(quote, routed.provider, mode, poll_seconds=seconds)
        return [self.cache[s] for s in wanted if s in self.cache]

    # --- state ------------------------------------------------------------------------

    def _prev_close(self, symbol: str, quote: Quote) -> float | None:
        if quote.prev_close:
            return quote.prev_close
        if self.duck is None:
            return None
        day = quote.ts.astimezone(UTC).date()
        key = (symbol, day)
        if key not in self._prev:
            try:
                self._prev[key] = prev_close(self.duck, symbol, day)
            except Exception:
                log.exception("Previous close lookup failed for %s", symbol)
                self._prev[key] = None
        return self._prev[key]

    def ingest(
        self, quote: Quote, provider: str, mode: QuoteMode, *, poll_seconds: int | None = None
    ) -> QuoteState:
        symbol = quote.symbol.strip().upper()
        before = self.cache.get(symbol)
        if before is not None and quote.ts < before.ts:
            return before  # out of order
        same_day = before is not None and before.ts.date() == quote.ts.date()
        keep = before if same_day else None
        state = QuoteState(
            symbol=symbol, last=quote.last, ts=quote.ts, provider=provider, mode=mode,
            badge=badge(mode, quote.venue, poll_seconds),
            bid=quote.bid if quote.bid is not None else keep.bid if keep else None,
            ask=quote.ask if quote.ask is not None else keep.ask if keep else None,
            open=quote.open or (keep.open if keep else None),
            high=max(filter(None, [quote.high, quote.last, keep.high if keep else None])),
            low=min(filter(None, [quote.low, quote.last, keep.low if keep else None])),
            prev_close=self._prev_close(symbol, quote) or (keep.prev_close if keep else None),
            volume=quote.volume if quote.volume is not None else keep.volume if keep else None,
            venue=quote.venue,
        )  # fmt: skip
        if keep is None and state.open is None:
            state = replace(state, open=quote.last)
        self.cache[symbol] = state
        self._bar(symbol, quote)
        self._dirty.add(symbol)
        return state

    def _bar(self, symbol: str, quote: Quote) -> None:
        t = quote.ts.astimezone(UTC).replace(second=0, microsecond=0)
        traded = 0.0
        if quote.volume is not None:
            prior = self._volume.get(symbol)
            traded = max(0.0, quote.volume - prior) if prior is not None else 0.0
            self._volume[symbol] = quote.volume
        bar = self.bars.get(symbol)
        if bar is None or t > bar.t:
            self.bars[symbol] = LiveBar(t, quote.last, quote.last, quote.last, quote.last, traded)
        elif t == bar.t:
            self.bars[symbol] = LiveBar(t, bar.o, max(bar.h, quote.last), min(bar.l, quote.last),
                                        quote.last, bar.v + traded)  # fmt: skip

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(FLUSH)
            try:
                await self.flush()
            except Exception:
                log.exception("Quote flush failed")

    async def flush(self) -> None:
        """Publish every symbol updated since the last flush (≤ MAX_RATE/s per symbol)."""
        dirty, self._dirty = self._dirty, set()
        for symbol in sorted(dirty):
            await self._publish(f"q:{symbol}", self.cache[symbol].to_json())
            bar = self.bars.get(symbol)
            if bar is not None:
                await self._publish(f"b1m:{symbol}", {
                    "t": bar.t.isoformat(), "o": bar.o, "h": bar.h, "l": bar.l, "c": bar.c,
                    "v": bar.v,
                })  # fmt: skip

    def cached(self, channel: str) -> dict[str, Any] | None:
        """Current state for a channel, sent to a browser as soon as it subscribes."""
        kind, _, symbol = channel.partition(":")
        if kind == "q" and symbol in self.cache:
            return self.cache[symbol].to_json()
        if kind == "b1m" and symbol in self.bars:
            b = self.bars[symbol]
            return {"t": b.t.isoformat(), "o": b.o, "h": b.h, "l": b.l, "c": b.c, "v": b.v}
        return None
