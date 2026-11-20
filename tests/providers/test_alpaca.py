# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alpaca plugin: contract kit on synthetic fixtures, plus parsing and behaviour edge cases.

Fixtures: `uv run python tests/fixtures/synthetic/alpaca.py` (invented values).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar

import httpx
import pytest
from pydantic import SecretStr

from cerno.plugin_sdk import (
    AuthError,
    Capability,
    NotFoundError,
    ProviderContext,
    ProviderError,
    RateLimitedError,
    WebSocket,
)
from cerno.plugin_sdk.schemas import (
    Adjustment,
    BarsRequest,
    IntradayBarsRequest,
    NewsRequest,
    QuotesRequest,
    SearchRequest,
    StreamRequest,
    SymbolRangeRequest,
    UniverseRequest,
)
from cerno.plugin_sdk.testing import FixedClock, ProviderContract, ReplaySocket
from cerno.providers.builtin.alpaca import AlpacaConfig, AlpacaProvider, parse

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes" / "alpaca"
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
CONFIG = AlpacaConfig(api_key_id=SecretStr("PKTESTKEY"), api_secret_key=SecretStr("SECRET"))


class TestAlpacaContract(ProviderContract):
    provider_cls = AlpacaProvider
    config = CONFIG
    cassette_dir = CASSETTES
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["aapl", "MSFT", "ZZZZ"]),
        Capability.QUOTES_STREAM: StreamRequest(symbols=["AAPL", "MSFT"]),
        Capability.BARS_DAILY: BarsRequest(
            symbol="AAPL", start=date(2026, 11, 2), end=date(2026, 11, 6)
        ),
        Capability.BARS_INTRADAY: IntradayBarsRequest(
            symbol="AAPL",
            start=datetime(2026, 11, 20, 14, 30, tzinfo=UTC),
            end=datetime(2026, 11, 20, 15, 0, tzinfo=UTC),
            interval_minutes=5,
        ),
        Capability.NEWS_HEADLINES: NewsRequest(symbols=["AAPL"], limit=2),
        Capability.REFERENCE_UNIVERSE: UniverseRequest(),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.CORPORATE_SPLITS: SymbolRangeRequest(symbol="AAPL", start=date(2020, 1, 1)),
        Capability.CORPORATE_DIVIDENDS: SymbolRangeRequest(symbol="AAPL", start=date(2020, 1, 1)),
    }


Handler = Callable[[httpx.Request], httpx.Response]


def make(
    handler: Handler | None = None,
    frames: list[str] | None = None,
    config: AlpacaConfig = CONFIG,
) -> tuple[AlpacaProvider, ReplaySocket, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (handler or (lambda r: httpx.Response(200, json={})))(request)

    socket = ReplaySocket(frames or [])

    @asynccontextmanager
    async def connect(url: str) -> AsyncIterator[WebSocket]:
        yield socket

    ctx = ProviderContext(
        http=httpx.AsyncClient(transport=httpx.MockTransport(record)),
        clock=FixedClock(NOW),
        ws_connect=connect,
    )
    return AlpacaProvider(config, ctx), socket, seen


# --- parsing -----------------------------------------------------------------------------


def test_nanosecond_timestamps_parse() -> None:
    assert parse.ts("2026-11-20T15:00:00.123456789Z") == datetime(
        2026, 11, 20, 15, 0, 0, 123456, tzinfo=UTC
    )
    assert parse.ts("2026-11-20T15:00:00Z").tzinfo is not None


def test_daily_bars_use_new_york_session_date() -> None:
    # 04:00Z in summer (EDT) and 05:00Z in winter (EST) are both New York midnight.
    rows = [
        {"t": "2026-07-01T04:00:00Z", "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 10},
        {"t": "2026-12-01T05:00:00Z", "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 10},
        {"t": "2026-12-02T05:00:00Z", "o": 1, "h": None, "l": 0.5, "c": 1.5, "v": 10},
    ]
    out = parse.bars(rows, daily=True, total_return=True)
    assert [b.ts for b in out] == [
        datetime(2026, 7, 1, tzinfo=UTC),
        datetime(2026, 12, 1, tzinfo=UTC),
    ]
    assert out[0].adj_close == 1.5


def test_iex_snapshot_hides_partial_volume() -> None:
    body = {"latestTrade": {"t": "2026-11-20T15:00:00Z", "p": 10.0}, "dailyBar": {"v": 5000}}
    iex = parse.snapshot("X", body, iex=True)
    sip = parse.snapshot("X", body, iex=False)
    assert iex is not None and iex.volume is None and iex.venue == "IEX"
    assert sip is not None and sip.volume == 5000 and sip.venue is None
    assert parse.snapshot("X", {}, iex=True) is None


def test_search_ranks_ticker_then_name() -> None:
    refs = parse.assets([
        {"symbol": "APLE", "name": "Apple Hospitality", "status": "active", "exchange": "NYSE"},
        {"symbol": "AAPL", "name": "Apple Inc.", "status": "active", "exchange": "NASDAQ"},
        {"symbol": "OLDA", "name": "Apple Old", "status": "inactive", "exchange": "OTC"},
        {"symbol": "BTC/USD", "name": "Bitcoin", "class": "crypto"},
    ])  # fmt: skip
    assert [r.symbol for r in parse.search(refs, "aapl", 5)] == ["AAPL"]
    assert [r.symbol for r in parse.search(refs, "apple", 5)] == ["AAPL", "APLE"]
    assert parse.search(refs, " ", 5) == []
    assert refs[2].exchange is None and not refs[2].active


@pytest.mark.parametrize(
    ("code", "error"),
    [(402, AuthError), (409, AuthError), (405, RateLimitedError), (500, ProviderError)],
)
def test_stream_error_codes(code: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        parse.StreamState(iex=True).handle([{"T": "error", "code": code, "msg": "x"}])


def test_stream_merges_book_into_trades() -> None:
    state = parse.StreamState(iex=True)
    assert state.handle([{"T": "q", "S": "A", "bp": 9.9, "ap": 10.1}]) == []
    [q] = state.handle([{"T": "t", "S": "A", "p": 10.0, "t": "2026-11-20T15:00:00Z"}])
    assert (q.bid, q.ask, q.venue) == (9.9, 10.1, "IEX")


# --- provider behaviour ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_keys_in_headers_and_paper_host() -> None:
    p, _, seen = make(lambda r: httpx.Response(200, json=[]))
    await p.reference_universe(UniverseRequest())
    assert seen[0].url.host == "paper-api.alpaca.markets"
    assert seen[0].headers["APCA-API-KEY-ID"] == "PKTESTKEY"
    assert "SECRET" not in str(seen[0].url)

    live = AlpacaConfig(api_key_id=SecretStr("AKLIVE"), api_secret_key=SecretStr("S"))
    p, _, seen = make(lambda r: httpx.Response(200, json=[]), config=live)
    await p.reference_universe(UniverseRequest())
    assert seen[0].url.host == "api.alpaca.markets"


@pytest.mark.asyncio
async def test_healthcheck_detects_paid_plan_and_bad_keys() -> None:
    p, _, _ = make(lambda r: httpx.Response(200, json={}))
    health = await p.healthcheck()
    assert health.ok and health.plan == "Algo Trader Plus (SIP)"
    assert "ALPACA_FEED=sip" in health.message

    p, _, seen = make(lambda r: httpx.Response(401, json={"message": "forbidden"}))
    health = await p.healthcheck()
    assert not health.ok and "rejected" in health.message
    assert len(seen) == 1  # no IEX retry for bad keys


@pytest.mark.asyncio
async def test_intraday_inside_sip_delay_is_not_found() -> None:
    p, _, seen = make()
    with pytest.raises(NotFoundError):
        await p.bars_intraday(
            IntradayBarsRequest(
                symbol="AAPL",
                start=datetime(2026, 11, 20, 14, 50, tzinfo=UTC),
                end=datetime(2026, 11, 20, 15, 0, tzinfo=UTC),
            )
        )
    assert seen == []


@pytest.mark.asyncio
async def test_total_return_bars_request_all_adjustments() -> None:
    body = {"bars": [{"t": "2026-11-02T05:00:00Z", "o": 1, "h": 2, "l": 1, "c": 2, "v": 3}]}
    p, _, seen = make(lambda r: httpx.Response(200, json=body))
    bars = await p.bars_daily(
        BarsRequest(
            symbol="aapl", start=date(2026, 11, 2), end=date(2026, 11, 2), adjust=Adjustment.TOTAL
        )
    )
    assert seen[0].url.params["adjustment"] == "all"
    assert seen[0].url.path == "/v2/stocks/AAPL/bars"
    assert bars[0].adj_close == 2

    p, _, _ = make(lambda r: httpx.Response(200, json={"bars": []}))
    with pytest.raises(NotFoundError):
        await p.bars_daily(BarsRequest(symbol="X", start=date(2026, 1, 1), end=date(2026, 1, 2)))


@pytest.mark.asyncio
async def test_universe_type_filter_unsupported_and_assets_cached() -> None:
    p, _, seen = make(lambda r: httpx.Response(200, json=[]))
    with pytest.raises(NotFoundError):
        await p.reference_universe(UniverseRequest(security_types=["etf"]))
    await p.reference_search(SearchRequest(query="a"))
    await p.reference_search(SearchRequest(query="b"))
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_stream_authenticates_then_subscribes_once() -> None:
    frames = [
        json.dumps([{"T": "success", "msg": "connected"}]),
        json.dumps([{"T": "success", "msg": "authenticated"}]),
        json.dumps([{"T": "t", "S": "AAPL", "p": 1.0, "t": "2026-11-20T15:00:00Z"}]),
    ]
    p, socket, _ = make(frames=frames)
    got = []
    with pytest.raises(ProviderError, match="closed"):
        async for q in p.quotes_stream(StreamRequest(symbols=["aapl", "AAPL"])):
            got.append(q)
    sent = [json.loads(m) for m in socket.sent]
    assert sent[0] == {"action": "auth", "key": "PKTESTKEY", "secret": "SECRET"}
    assert sent[1] == {"action": "subscribe", "trades": ["AAPL"], "quotes": ["AAPL"]}
    assert len(sent) == 2 and len(got) == 1


@pytest.mark.asyncio
async def test_stream_auth_failure() -> None:
    p, _, _ = make(frames=[json.dumps([{"T": "error", "code": 402, "msg": "auth failed"}])])
    with pytest.raises(AuthError):
        async for _ in p.quotes_stream(StreamRequest(symbols=["AAPL"])):
            pass


@pytest.mark.asyncio
async def test_news_pages_until_limit() -> None:
    def page(r: httpx.Request) -> httpx.Response:
        n = 1 if "page_token" not in r.url.params else 2
        item = {
            "id": n,
            "headline": f"H{n}",
            "url": f"https://example.com/{n}",
            "created_at": "2026-11-20T10:00:00Z",
            "symbols": [],
            "source": "benzinga",
        }
        return httpx.Response(
            200, json={"news": [item], "next_page_token": "t" if n == 1 else None}
        )

    p, _, seen = make(page)
    items = await p.news_headlines(NewsRequest(limit=5, since=datetime(2026, 11, 19, tzinfo=UTC)))
    assert [i.id for i in items] == ["alpaca:1", "alpaca:2"]
    assert items[0].source == "Benzinga"
    assert seen[0].url.params["start"] == "2026-11-19T00:00:00Z"
    assert len(seen) == 2
