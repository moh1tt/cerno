# SPDX-License-Identifier: AGPL-3.0-or-later
"""Twelve Data plugin: contract kit on synthetic fixtures, plus parsing and behaviour edge cases.

Fixtures: `uv run python tests/fixtures/synthetic/twelvedata.py` (invented values).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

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
)
from cerno.plugin_sdk.schemas import (
    BarsRequest,
    IntradayBarsRequest,
    QuotesRequest,
    SearchRequest,
    SymbolRequest,
)
from cerno.plugin_sdk.testing import FixedClock, ProviderContract
from cerno.providers.builtin.twelvedata import TwelveDataConfig, TwelveDataProvider, parse

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes" / "twelvedata"
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
CONFIG = TwelveDataConfig(api_key=SecretStr("test-key"))


class TestTwelveDataContract(ProviderContract):
    provider_cls = TwelveDataProvider
    config = CONFIG
    cassette_dir = CASSETTES
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.BARS_DAILY: BarsRequest(
            symbol="AAPL", start=date(2026, 11, 2), end=date(2026, 11, 6)
        ),
        Capability.BARS_INTRADAY: IntradayBarsRequest(
            symbol="AAPL",
            start=datetime(2026, 11, 20, 14, 30, tzinfo=UTC),
            end=datetime(2026, 11, 20, 15, 0, tzinfo=UTC),
            interval_minutes=5,
        ),
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["AAPL", "MSFT"]),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
    }


def make(
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[TwelveDataProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    ctx = ProviderContext(
        http=httpx.AsyncClient(transport=httpx.MockTransport(record)), clock=FixedClock(NOW)
    )
    return TwelveDataProvider(CONFIG, ctx), seen


def ok(body: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _r: httpx.Response(200, json=body)


# --- parsing ---------------------------------------------------------------------------------


def test_check_error_raises_auth_on_401_body() -> None:
    with pytest.raises(AuthError):
        parse.check_error({"status": "error", "code": 401, "message": "API key is invalid"})
    # should not raise for status=ok
    parse.check_error({"status": "ok", "values": []})
    parse.check_error([])  # non-dict is fine


@pytest.mark.parametrize(
    ("body", "exc_type"),
    [
        ({"status": "error", "code": 401, "message": "bad key"}, AuthError),
        ({"status": "error", "code": 403, "message": "plan restricted"}, None),
        ({"status": "error", "code": 429, "message": "rate limit"}, RateLimitedError),
        ({"status": "error", "code": 500, "message": "server error"}, ProviderError),
    ],
)
def test_check_error_raises_typed_exceptions(body: dict[str, Any], exc_type: type | None) -> None:
    if exc_type is None:
        from cerno.plugin_sdk import PlanRestrictedError

        exc_type = PlanRestrictedError
    with pytest.raises(exc_type):
        parse.check_error(body)


def test_bars_parse_all_values_as_strings() -> None:
    rows = [
        {
            "datetime": "2026-11-02",
            "open": "224.60",
            "high": "226.10",
            "low": "223.60",
            "close": "225.10",
            "volume": "50000000",
        },
        {
            "datetime": "2026-11-03",
            "open": "225.90",
            "high": "227.40",
            "low": "224.90",
            "close": "226.40",
            "volume": "48000000",
        },
    ]
    bars = parse.bars(rows)
    assert len(bars) == 2
    assert bars[0].ts.date() == date(2026, 11, 2)
    assert bars[1].close == pytest.approx(226.40)
    # sorted ascending
    assert bars[0].ts < bars[1].ts


def test_bars_skips_rows_with_missing_ohlc() -> None:
    rows = [
        {
            "datetime": "2026-11-02",
            "open": "224.60",
            "high": None,
            "low": "223.60",
            "close": "225.10",
            "volume": "50000000",
        },
        {
            "datetime": "2026-11-03",
            "open": "225.90",
            "high": "227.40",
            "low": "224.90",
            "close": "226.40",
            "volume": "48000000",
        },
    ]
    assert len(parse.bars(rows)) == 1


def test_quotes_handles_single_symbol_response() -> None:
    body = {
        "symbol": "AAPL",
        "close": "231.40",
        "datetime": "2026-11-20 14:59:59",
        "exchange_timezone": "America/New_York",
        "open": "229.30",
        "high": "232.00",
        "low": "228.60",
        "previous_close": "228.90",
        "status": "ok",
    }
    result = parse.quotes(body, ["AAPL"])
    assert len(result) == 1
    assert result[0].symbol == "AAPL"
    assert result[0].last == pytest.approx(231.40)


def test_quotes_handles_multi_symbol_response() -> None:
    body = {
        "AAPL": {
            "symbol": "AAPL",
            "close": "231.40",
            "datetime": "2026-11-20 14:59:59",
            "exchange_timezone": "America/New_York",
            "status": "ok",
        },
        "MSFT": {
            "symbol": "MSFT",
            "close": "452.10",
            "datetime": "2026-11-20 14:59:59",
            "exchange_timezone": "America/New_York",
            "status": "ok",
        },
    }
    result = parse.quotes(body, ["AAPL", "MSFT"])
    assert len(result) == 2
    symbols = {q.symbol for q in result}
    assert symbols == {"AAPL", "MSFT"}


def test_quotes_skips_error_symbols_in_batch() -> None:
    body = {
        "AAPL": {
            "symbol": "AAPL",
            "close": "231.40",
            "datetime": "2026-11-20 14:59:59",
            "exchange_timezone": "America/New_York",
            "status": "ok",
        },
        "FAKE": {"status": "error", "code": 404, "message": "Symbol not found"},
    }
    result = parse.quotes(body, ["AAPL", "FAKE"])
    assert len(result) == 1
    assert result[0].symbol == "AAPL"


def test_profile_returns_none_for_missing_fields() -> None:
    assert parse.profile({}) is None
    assert parse.profile({"symbol": "AAPL"}) is None


def test_search_respects_limit() -> None:
    body = {
        "data": [
            {
                "symbol": f"X{i}",
                "instrument_name": f"Company {i}",
                "instrument_type": "Common Stock",
            }
            for i in range(10)
        ],
        "status": "ok",
    }
    assert len(parse.search(body, 3)) == 3


# --- provider behaviour ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_key_is_in_query_param_never_header() -> None:
    p, seen = make(ok({"current_usage": 1, "plan_limit": 800}))
    health = await p.healthcheck()
    assert health.ok
    assert seen[0].url.params["apikey"] == "test-key"
    assert "test-key" not in str(seen[0].headers)


@pytest.mark.asyncio
async def test_embedded_error_401_raises_auth_error() -> None:
    p, _ = make(ok({"status": "error", "code": 401, "message": "API key is invalid"}))
    with pytest.raises(AuthError):
        await p.reference_profile(SymbolRequest(symbol="AAPL"))


@pytest.mark.asyncio
async def test_embedded_error_429_raises_rate_limited() -> None:
    p, _ = make(ok({"status": "error", "code": 429, "message": "rate limit"}))
    with pytest.raises(RateLimitedError):
        await p.bars_daily(BarsRequest(symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 1, 2)))


@pytest.mark.asyncio
async def test_empty_values_raises_not_found() -> None:
    p, _ = make(ok({"meta": {}, "values": [], "status": "ok"}))
    with pytest.raises(NotFoundError):
        await p.bars_daily(BarsRequest(symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 1, 2)))


@pytest.mark.asyncio
async def test_symbol_is_uppercased_in_requests() -> None:
    p, seen = make(
        ok(
            {
                "symbol": "AAPL",
                "close": "231.40",
                "datetime": "2026-11-20",
                "exchange_timezone": "America/New_York",
                "status": "ok",
            }
        )
    )
    result = await p.quotes_snapshot(QuotesRequest(symbols=["aapl"]))
    assert len(result) == 1
    assert seen[0].url.params["symbol"] == "AAPL"


@pytest.mark.asyncio
async def test_quote_batch_splits_at_120() -> None:
    p, seen = make(ok({}))
    with pytest.raises(NotFoundError):
        await p.quotes_snapshot(QuotesRequest(symbols=[f"S{i:03}" for i in range(250)]))
    # 250 symbols → 3 requests (120, 120, 10)
    assert len(seen) == 3
    # second batch starts where first ended
    batch_sizes = [len(r.url.params["symbol"].split(",")) for r in seen]
    assert batch_sizes == [120, 120, 10]


@pytest.mark.asyncio
async def test_healthcheck_returns_unhealthy_on_bad_response() -> None:
    p, _ = make(ok([]))  # list instead of dict → unexpected
    health = await p.healthcheck()
    assert not health.ok


@pytest.mark.asyncio
async def test_http_500_raises_provider_error() -> None:
    p, _ = make(lambda _r: httpx.Response(500, json={"message": "boom"}))
    with pytest.raises(ProviderError):
        await p.reference_profile(SymbolRequest(symbol="AAPL"))
