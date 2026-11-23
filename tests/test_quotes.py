# SPDX-License-Identifier: AGPL-3.0-or-later
"""Market calendar and real-time quotes (MD-20..25)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from cerno.bars.store import write_daily
from cerno.core.paths import DataDir
from cerno.market.calendar import (
    MarketState,
    early_close,
    holidays,
    is_session,
    next_session,
    previous_session,
    status,
)
from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Latency,
    ProviderContext,
    ProviderError,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import Bar, Quote, StreamRequest
from cerno.providers import ProviderLayer
from cerno.providers.budget import BudgetManager
from cerno.providers.cache import ResponseCache
from cerno.providers.circuit import CircuitBreaker
from cerno.providers.registry import ProviderRegistry
from cerno.providers.router import CapabilityRouter
from cerno.quotes.service import QuoteMode, QuoteService, badge, poll_interval
from cerno.storage import open_storage
from tests.providers.fakes import FakeClock, ScriptedProvider

NY = ZoneInfo("America/New_York")


def at(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm), NY)


# --- calendar --------------------------------------------------------------------------------

# Published NYSE holiday schedules.
PUBLISHED = {
    2024: ["01-01", "01-15", "02-19", "03-29", "05-27", "06-19", "07-04", "09-02", "11-28",
           "12-25"],
    2025: ["01-01", "01-09", "01-20", "02-17", "04-18", "05-26", "06-19", "07-04", "09-01",
           "11-27", "12-25"],
    2026: ["01-01", "01-19", "02-16", "04-03", "05-25", "06-19", "07-03", "09-07", "11-26",
           "12-25"],
    2027: ["01-01", "01-18", "02-15", "03-26", "05-31", "06-18", "07-05", "09-06", "11-25",
           "12-24"],
    2022: ["01-17", "02-21", "04-15", "05-30", "06-20", "07-04", "09-05", "11-24", "12-26"],
}  # fmt: skip


@pytest.mark.parametrize("year", sorted(PUBLISHED))
def test_holidays_match_the_published_schedule(year: int) -> None:
    assert sorted(d.strftime("%m-%d") for d in holidays(year)) == PUBLISHED[year]


def test_early_closes() -> None:
    assert early_close(date(2024, 7, 3)) and early_close(date(2024, 11, 29))
    assert early_close(date(2024, 12, 24)) and early_close(date(2026, 11, 27))
    assert not early_close(date(2026, 7, 2))  # July 3 is the observed holiday
    assert not early_close(date(2021, 12, 23))  # Dec 24 2021 was the observed Christmas
    assert not early_close(date(2026, 7, 3))  # a holiday isn't an early close


def test_session_navigation() -> None:
    assert previous_session(date(2026, 11, 27)) == date(2026, 11, 25)  # over Thanksgiving
    assert next_session(date(2026, 12, 31)) == date(2027, 1, 4)
    assert not is_session(date(2026, 11, 28))


@pytest.mark.parametrize(
    ("moment", "state", "change"),
    [
        (at(date(2026, 11, 23), 3, 59), MarketState.CLOSED, at(date(2026, 11, 23), 4)),
        (at(date(2026, 11, 23), 4), MarketState.PRE, at(date(2026, 11, 23), 9, 30)),
        (at(date(2026, 11, 23), 9, 30), MarketState.OPEN, at(date(2026, 11, 23), 16)),
        (at(date(2026, 11, 23), 16), MarketState.POST, at(date(2026, 11, 23), 20)),
        (at(date(2026, 11, 23), 20), MarketState.CLOSED, at(date(2026, 11, 24), 4)),
        (at(date(2026, 11, 26), 12), MarketState.CLOSED, at(date(2026, 11, 27), 4)),  # holiday
        (at(date(2026, 11, 27), 13), MarketState.POST, at(date(2026, 11, 27), 17)),  # early
        (at(date(2026, 11, 28), 12), MarketState.CLOSED, at(date(2026, 11, 30), 4)),  # Saturday
    ],
)
def test_status(moment: datetime, state: MarketState, change: datetime) -> None:
    s = status(moment)
    assert (s.state, s.next_change) == (state, change)


def test_status_names_the_holiday() -> None:
    s = status(at(date(2026, 11, 26), 12))
    assert s.holiday == "Thanksgiving Day" and s.session == date(2026, 11, 27) and s.early_close


# --- polling & badges ----------------------------------------------------------------------


def test_poll_interval_keeps_polling_within_a_quarter_of_each_window() -> None:
    tiingo = [(Window.HOUR, 50), (Window.DAY, 1000)]
    assert poll_interval(tiingo, 1) == 346  # 1000/day x 25% -> one call per 345.6 s
    assert poll_interval(tiingo, 2) == 692
    assert poll_interval([(Window.MINUTE, 60)], 1) == 60  # the floor
    assert poll_interval([], 1) == 60


def test_badges() -> None:
    assert badge(QuoteMode.LIVE, "IEX") == "Live (IEX)"
    assert badge(QuoteMode.LIVE) == "Live"
    assert badge(QuoteMode.DELAYED) == "Delayed ~15m"
    assert badge(QuoteMode.POLLING, poll_seconds=60) == "Polling 60s"
    assert badge(QuoteMode.POLLING, poll_seconds=346) == "Polling 6m"
    assert badge(QuoteMode.DEMO) == "Demo"


# --- service -------------------------------------------------------------------------------


class Streamer(ScriptedProvider):
    """Streams 2 symbols per connection, or fails when `broken`."""

    id = "streamer"
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.QUOTES_STREAM: CapabilitySpec(latency=Latency.REALTIME, max_ws_symbols=2),
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(latency=Latency.REALTIME),
    }
    rate_limits: ClassVar[tuple[RateLimit, ...]] = (RateLimit(60, Window.MINUTE),)
    broken = False

    async def quotes_stream(self, req: StreamRequest) -> AsyncIterator[Quote]:
        if self.broken:
            raise ProviderError("feed down")
        for i in range(3):
            for symbol in req.symbols:
                yield Quote(symbol=symbol, ts=datetime.now(UTC), last=100.0 + i)
        await asyncio.sleep(3600)


class Demo(Streamer):
    id = "demo"
    requires_key = False


def make_service(
    *classes: type[ScriptedProvider],
    subscribed: set[str] | None = None,
    watched: list[str] | None = None,
    published: list[tuple[str, Any]] | None = None,
) -> QuoteService:
    clock = FakeClock()
    environ = {f"{cls.id.upper()}_API_KEY": "k" for cls in classes}
    registry = ProviderRegistry(classes, environ, ProviderContext(http=httpx.AsyncClient()))
    router = CapabilityRouter(
        registry,
        BudgetManager(clock=clock),
        CircuitBreaker(clock=clock),
        ResponseCache(clock=clock),
        clock=clock,
    )
    layer = ProviderLayer(http=httpx.AsyncClient(), registry=registry, router=router)
    sink = published if published is not None else []

    async def publish(channel: str, data: Any) -> None:
        sink.append((channel, data))

    return QuoteService(
        layer, publish, lambda: subscribed or set(), lambda: watched or [], clock=clock.now
    )  # fmt: skip


def quote(symbol: str, last: float, ts: datetime, **kw: Any) -> Quote:
    return Quote(symbol=symbol, ts=ts, last=last, **kw)


def test_ingest_tracks_the_day_and_ignores_stale_ticks() -> None:
    service = make_service(Streamer)
    t = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)
    service.ingest(quote("AAPL", 100, t, prev_close=98, volume=1000), "streamer", QuoteMode.LIVE)
    service.ingest(quote("AAPL", 103, t + timedelta(seconds=5), volume=1500), "streamer",
                   QuoteMode.LIVE)  # fmt: skip
    state = service.ingest(quote("AAPL", 99, t + timedelta(seconds=70), volume=1600), "streamer",
                           QuoteMode.LIVE)  # fmt: skip
    assert (state.open, state.high, state.low, state.prev_close) == (100, 103, 99, 98)
    assert state.change == pytest.approx(1) and state.change_pct == pytest.approx(1 / 98)
    assert service.ingest(quote("AAPL", 1, t), "streamer", QuoteMode.LIVE).last == 99  # stale
    bar = service.bars["AAPL"]  # the 15:01 minute: one tick, 100 shares since the last
    assert (bar.t, bar.o, bar.c, bar.v) == (t + timedelta(minutes=1), 99, 99, 100)
    next_day = service.ingest(quote("AAPL", 101, t + timedelta(days=1)), "streamer",
                              QuoteMode.LIVE)  # fmt: skip
    assert (next_day.open, next_day.high, next_day.low) == (101, 101, 101)


def test_previous_close_comes_from_stored_daily_bars(tmp_path: Path) -> None:
    storage = open_storage(DataDir(tmp_path / "data"))
    try:
        with storage.duck.cursor() as cur:
            cur.execute("INSERT INTO issuer (id, name) VALUES ('i', 'I')")
            cur.execute("INSERT INTO security (id, issuer_id, ticker, active) "
                        "VALUES ('s', 'i', 'AAPL', true)")  # fmt: skip
        write_daily(storage.duck, "s", "x", [
            Bar(ts=datetime(2026, 11, d, tzinfo=UTC), open=1, high=1, low=1, close=float(d),
                volume=1) for d in (19, 20, 23)
        ], datetime.now(UTC))  # fmt: skip
        service = make_service(Streamer)
        service.duck = storage.duck
        t = datetime(2026, 11, 23, 15, tzinfo=UTC)
        assert service.ingest(quote("AAPL", 21, t), "x", QuoteMode.LIVE).prev_close == 20
    finally:
        storage.close()


def test_flush_coalesces_ticks() -> None:
    published: list[tuple[str, Any]] = []
    service = make_service(Streamer, published=published)
    t = datetime(2026, 11, 23, 15, tzinfo=UTC)
    for i in range(50):
        service.ingest(quote("AAPL", 100 + i, t + timedelta(milliseconds=i)), "s", QuoteMode.LIVE)
    asyncio.run(service.flush())
    assert [c for c, _ in published] == ["q:AAPL", "b1m:AAPL"]
    assert published[0][1]["last"] == 149 and published[1][1]["h"] == 149
    asyncio.run(service.flush())
    assert len(published) == 2  # nothing new


def test_plan_streams_open_views_first_and_polls_the_overflow() -> None:
    service = make_service(Streamer, subscribed={"q:MSFT", "b1m:NVDA", "jobs"},
                           watched=["AAPL", "MSFT", "KO"])  # fmt: skip
    assert service.interest() == ["MSFT", "NVDA", "AAPL", "KO"]
    assert service.plan(service.interest()) == ("streamer", ("MSFT", "NVDA"), ("AAPL", "KO"))


def test_demo_never_mixes_with_a_real_provider() -> None:
    assert make_service(Streamer, Demo).sources(Capability.QUOTES_STREAM) == ["streamer"]
    assert make_service(Demo).sources(Capability.QUOTES_STREAM) == ["demo"]


def test_a_failing_stream_falls_back_to_polling() -> None:
    async def scenario() -> tuple[str | None, list[str], str | None]:
        service = make_service(Streamer, subscribed={"q:AAPL"})
        provider = service.layer.registry.get("streamer")
        assert isinstance(provider, Streamer)
        provider.broken = True
        service.reconfigure()
        assert service.status.provider == "streamer"
        for _ in range(200):  # three failures with 1-2-5 s backoff, sped up
            await asyncio.sleep(0)
            if service._stream_down_until:
                break
            if service._stream_task and not service._stream_task.done():
                await asyncio.sleep(0.01)
        await service.stop()
        service._plan = (None, (), ())
        service.reconfigure()
        result = (service.status.provider, service.status.polled, service.status.error)
        await service.stop()
        return result

    import cerno.quotes.service as module

    original = module.STREAM_BACKOFF
    module.STREAM_BACKOFF = (0, 0, 0)  # type: ignore[assignment]
    try:
        provider, polled, error = asyncio.run(scenario())
    finally:
        module.STREAM_BACKOFF = original  # type: ignore[assignment]
    assert provider is None and polled == ["AAPL"] and error == "feed down"


def test_streamed_quotes_reach_the_cache() -> None:
    async def scenario() -> dict[str, float]:
        service = make_service(Streamer, subscribed={"q:AAPL", "q:MSFT"})
        service.reconfigure()
        for _ in range(100):
            await asyncio.sleep(0.01)
            if len(service.cache) == 2 and service.cache["MSFT"].last == 102:
                break
        await service.stop()
        return {s: q.last for s, q in service.cache.items()}

    assert asyncio.run(scenario()) == {"AAPL": 102, "MSFT": 102}


# --- API -----------------------------------------------------------------------------------


def test_demo_quotes_over_rest_and_websocket(client: TestClient) -> None:
    body = client.get("/api/v1/quotes", params={"symbols": "aapl, msft,NOPE"}).json()
    assert [q["symbol"] for q in body["data"]] == ["AAPL", "MSFT"]
    assert body["data"][0]["badge"] == "Demo" and body["meta"]["missing_capabilities"] == []
    assert client.get("/api/v1/quotes", params={"symbols": ""}).status_code == 422
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"op": "sub", "ch": ["q:AAPL"]})
        assert ws.receive_json()["op"] == "ack"
        first = ws.receive_json()  # the cached quote, right away
        assert first["ch"] == "q:AAPL" and first["data"]["symbol"] == "AAPL"
    feed = client.get("/api/v1/quotes/status").json()["data"]
    assert feed["mode"] in {"demo", None}


def test_market_status_endpoint(client: TestClient) -> None:
    data = client.get("/api/v1/market/status").json()["data"]
    assert data["state"] in {"pre", "open", "post", "closed"}
    assert datetime.fromisoformat(data["next_change"]) > datetime.now(UTC) - timedelta(seconds=5)


def test_quotes_for_unknown_symbols_are_left_out(client: TestClient) -> None:
    body = client.get("/api/v1/quotes", params={"symbols": "SPY,ZZZZ"})
    assert body.status_code == 200
    assert [q["symbol"] for q in body.json()["data"]] == ["SPY"]
    alone = client.get("/api/v1/quotes", params={"symbols": "ZZZZ,YYYY"})
    assert alone.status_code == 200 and alone.json()["data"] == []
