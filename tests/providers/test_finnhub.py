# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finnhub plugin: contract kit on synthetic fixtures, plus parsing and error edge cases.

Fixtures: `uv run python tests/fixtures/synthetic/finnhub.py` (invented values).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar

import httpx
import pytest
from pydantic import SecretStr

from cerno.plugin_sdk import AuthError, Capability, NotFoundError, ProviderContext, ProviderError
from cerno.plugin_sdk.schemas import (
    DateRangeRequest,
    NewsRequest,
    QuotesRequest,
    SearchRequest,
    StreamRequest,
    SymbolRequest,
)
from cerno.plugin_sdk.testing import FixedClock, ProviderContract, ReplaySocket
from cerno.providers.builtin.finnhub import FinnhubConfig, FinnhubProvider, parse

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes" / "finnhub"
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
CONFIG = FinnhubConfig(api_key=SecretStr("test-key"))


class TestFinnhubContract(ProviderContract):
    provider_cls = FinnhubProvider
    config = CONFIG
    cassette_dir = CASSETTES
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["aapl", "MSFT", "ZZZZ"]),
        Capability.QUOTES_STREAM: StreamRequest(symbols=["AAPL", "MSFT"]),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.NEWS_HEADLINES: NewsRequest(
            symbols=["AAPL"], since=datetime(2026, 11, 16, tzinfo=UTC), limit=10
        ),
        Capability.CALENDAR_EARNINGS: DateRangeRequest(
            start=date(2026, 11, 16), end=date(2026, 11, 27)
        ),
        Capability.ESTIMATES_SURPRISES: SymbolRequest(symbol="AAPL"),
        Capability.OWNERSHIP_INSIDERS: SymbolRequest(symbol="AAPL"),
    }


def provider(handler: httpx.MockTransport | None = None, frames: list[str] | None = None):
    transport = handler or httpx.MockTransport(lambda r: httpx.Response(200, json={}))
    socket = ReplaySocket(frames or [])

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def connect(url: str):
        connect.url = url  # type: ignore[attr-defined]
        yield socket

    ctx = ProviderContext(
        http=httpx.AsyncClient(transport=transport),
        clock=FixedClock(NOW),
        ws_connect=connect,
    )
    return FinnhubProvider(CONFIG, ctx), socket, connect


# --- parsing -----------------------------------------------------------------------------


def test_quote_zeroes_mean_unknown_symbol() -> None:
    assert parse.quote("ZZZZ", {"c": 0, "t": 0}) is None
    q = parse.quote("AAPL", {"c": 10.5, "o": 10, "h": 11, "l": 9.5, "pc": 10.1, "t": 1})
    assert q is not None and q.last == 10.5 and q.prev_close == 10.1


def test_search_keeps_us_listings_and_types() -> None:
    body = {"result": [
        {"symbol": "AAPL", "description": "APPLE INC", "type": "Common Stock"},
        {"symbol": "AAPL.MX", "description": "APPLE INC", "type": "Common Stock"},
        {"symbol": "BRK.B", "description": "BERKSHIRE B", "type": "Common Stock"},
        {"symbol": "SPY", "description": "SPDR S&P 500", "type": "ETP"},
    ]}  # fmt: skip
    refs = parse.search(body, limit=10)
    assert [(r.symbol, r.security_type) for r in refs] == [
        ("AAPL", "common"),
        ("BRK.B", "common"),
        ("SPY", "etf"),
    ]
    assert len(parse.search(body, limit=1)) == 1


def test_insider_shares_are_signed_like_form_4() -> None:
    rows = parse.insiders({"data": [
        {"name": "X", "change": -100, "share": 900, "transactionDate": "2026-01-02",
         "filingDate": "2026-01-03", "transactionCode": "S", "transactionPrice": 0},
        {"name": "Y", "change": None, "transactionDate": "2026-01-02", "transactionCode": "P"},
    ]})  # fmt: skip
    assert len(rows) == 1
    assert rows[0].shares == -100 and rows[0].price is None  # disposed (P0-05)
    assert rows[0].filed_at == datetime(2026, 1, 3, tzinfo=UTC)


def test_stream_frame_coalesces_to_latest_trade_per_symbol() -> None:
    frame = json.dumps({"type": "trade", "data": [
        {"s": "AAPL", "p": 1.0, "t": 2000}, {"s": "AAPL", "p": 2.0, "t": 1000},
        {"s": "MSFT", "p": 3.0, "t": 1500},
    ]})  # fmt: skip
    quotes = {q.symbol: q.last for q in parse.stream_frame(frame)}
    assert quotes == {"AAPL": 1.0, "MSFT": 3.0}
    assert parse.stream_frame('{"type":"ping"}') == []


def test_stream_frame_errors() -> None:
    with pytest.raises(AuthError):
        parse.stream_frame('{"type":"error","msg":"Subscribing to too many symbols"}')
    with pytest.raises(ProviderError):
        parse.stream_frame('{"type":"error","msg":"something else"}')


def test_earnings_hour_mapping() -> None:
    events = parse.earnings_calendar({"earningsCalendar": [
        {"symbol": "A", "date": "2026-01-02", "hour": "bmo"},
        {"symbol": "B", "date": "2026-01-02", "hour": ""},
        {"symbol": "", "date": "2026-01-02"},
    ]})  # fmt: skip
    assert [(e.symbol, e.time) for e in events] == [("A", "bmo"), ("B", "unknown")]


# --- provider behaviour ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_key_goes_in_header_not_url() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"c": 1, "t": 1})

    p, _, _ = provider(httpx.MockTransport(handle))
    await p.quotes_snapshot(QuotesRequest(symbols=["AAPL"]))
    assert seen[0].headers["X-Finnhub-Token"] == "test-key"
    assert "test-key" not in str(seen[0].url)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error"),
    [(401, AuthError), (403, AuthError), (429, ProviderError), (500, ProviderError)],
)
async def test_http_errors_map_to_sdk_errors(status: int, error: type[Exception]) -> None:
    p, _, _ = provider(httpx.MockTransport(lambda r: httpx.Response(status, text="nope")))
    with pytest.raises(error) as info:
        await p.reference_profile(SymbolRequest(symbol="AAPL"))
    assert "test-key" not in str(info.value)
    health = await p.healthcheck()
    assert not health.ok


@pytest.mark.asyncio
async def test_unknown_symbol_profile_is_not_found() -> None:
    p, _, _ = provider()
    with pytest.raises(NotFoundError):
        await p.reference_profile(SymbolRequest(symbol="ZZZZ"))


@pytest.mark.asyncio
async def test_stream_subscribes_and_reports_close_without_leaking_key() -> None:
    frame = json.dumps({"type": "trade", "data": [{"s": "AAPL", "p": 5.0, "t": 1000}]})
    p, socket, connect = provider(frames=[frame])
    got = []
    with pytest.raises(ProviderError) as info:
        async for q in p.quotes_stream(StreamRequest(symbols=["aapl", "AAPL", "msft"])):
            got.append(q)
    assert [q.last for q in got] == [5.0]
    assert [json.loads(m)["symbol"] for m in socket.sent] == ["AAPL", "MSFT"]
    assert "closed" in str(info.value) and "test-key" not in str(info.value)
    assert connect.url.endswith("token=test-key")  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_stream_connect_failure_hides_url() -> None:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def broken(url: str):
        raise OSError(f"cannot reach {url}")
        yield  # pragma: no cover

    ctx = ProviderContext(http=httpx.AsyncClient(), ws_connect=broken)
    p = FinnhubProvider(CONFIG, ctx)
    with pytest.raises(ProviderError) as info:
        async for _ in p.quotes_stream(StreamRequest(symbols=["AAPL"])):
            pass
    assert "test-key" not in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


@pytest.mark.asyncio
async def test_market_news_without_symbols() -> None:
    rows = [{"datetime": 1_795_186_800, "headline": "H", "url": "https://example.com/1", "id": 1}]
    p, _, _ = provider(httpx.MockTransport(lambda r: httpx.Response(200, json=rows)))
    items = await p.news_headlines(NewsRequest())
    assert [i.id for i in items] == ["finnhub:1"]
