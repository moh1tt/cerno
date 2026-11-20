# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tiingo plugin: contract kit on synthetic fixtures, plus parsing and behaviour edge cases.

Fixtures: `uv run python tests/fixtures/synthetic/tiingo.py` (invented values).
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
    PlanRestrictedError,
    ProviderContext,
    ProviderError,
)
from cerno.plugin_sdk.schemas import (
    Adjustment,
    BarsRequest,
    IntradayBarsRequest,
    NewsRequest,
    QuotesRequest,
    SearchRequest,
    SymbolRangeRequest,
    SymbolRequest,
)
from cerno.plugin_sdk.testing import FixedClock, ProviderContract
from cerno.providers.builtin.tiingo import TiingoConfig, TiingoProvider, parse

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes" / "tiingo"
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
CONFIG = TiingoConfig(api_key=SecretStr("test-key"))


class TestTiingoContract(ProviderContract):
    provider_cls = TiingoProvider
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
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["AAPL", "msft"]),
        Capability.CORPORATE_SPLITS: SymbolRangeRequest(symbol="AAPL"),
        Capability.CORPORATE_DIVIDENDS: SymbolRangeRequest(symbol="AAPL"),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.NEWS_HEADLINES: NewsRequest(symbols=["AAPL"], limit=5),
    }


def make(
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[TiingoProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    ctx = ProviderContext(
        http=httpx.AsyncClient(transport=httpx.MockTransport(record)), clock=FixedClock(NOW)
    )
    return TiingoProvider(CONFIG, ctx), seen


def ok(body: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _r: httpx.Response(200, json=body)


def row(d: str, c: float, *, split: float = 1.0, div: float = 0.0) -> dict[str, Any]:
    raw = dict.fromkeys(("open", "high", "low", "close"), c)
    adj = dict.fromkeys(("adjOpen", "adjHigh", "adjLow", "adjClose"), c / 2)
    return {"date": f"{d}T00:00:00.000Z", **raw, **adj, "volume": 100.0, "adjVolume": 200.0,
            "splitFactor": split, "divCash": div}  # fmt: skip


# --- parsing -----------------------------------------------------------------------------


def test_split_adjusted_bars_are_rebuilt_from_split_factor() -> None:
    rows = [row("2026-01-05", 30.0, split=3.0), row("2026-01-02", 90.0), row("2026-01-06", 31.0)]
    split = parse.bars(rows, Adjustment.SPLIT)
    assert [b.ts.date() for b in split] == [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6)]
    assert [b.close for b in split] == [30.0, 30.0, 31.0]
    assert split[0].volume == 300.0  # volume scales the other way
    raw = parse.bars(rows, Adjustment.RAW)
    assert [b.close for b in raw] == [90.0, 30.0, 31.0]
    total = parse.bars(rows, Adjustment.TOTAL)
    assert [b.close for b in total] == [45.0, 15.0, 15.5]
    assert all(b.adj_close == b.close for b in total)


def test_splits_and_dividends_from_daily_rows() -> None:
    rows = [row("2020-08-31", 1, split=4.0), row("2024-06-10", 1, split=0.1),
            row("2026-08-11", 1, div=0.27), row("2026-08-12", 1)]  # fmt: skip
    assert [(s.numerator, s.denominator) for s in parse.splits(rows)] == [(4.0, 1.0), (1.0, 10.0)]
    [dividend] = parse.dividends(rows)
    assert dividend.ex_date == date(2026, 8, 11) and dividend.amount == 0.27


def test_quote_prefers_last_sale_and_truncates_nanoseconds() -> None:
    q = parse.quote(
        {"ticker": "aapl", "last": 10.0, "lastSaleTimestamp": "2026-11-20T14:59:59.987654321+00:00"}
    )
    assert q is not None and q.symbol == "AAPL" and q.venue == "IEX" and q.volume is None
    assert q.ts == datetime(2026, 11, 20, 14, 59, 59, 987654, tzinfo=UTC)
    fallback = parse.quote(
        {"ticker": "X", "last": None, "tngoLast": 5.0, "timestamp": "2026-11-20T15:00:00+00:00"}
    )
    assert fallback is not None and fallback.last == 5.0
    assert parse.quote({"ticker": "X", "last": None, "tngoLast": None}) is None


@pytest.mark.parametrize(
    ("status", "detail", "error"),
    [
        (401, "Invalid token.", AuthError),
        (401, "Please supply a token", None),
        (403, "You do not have permission to access the News API", PlanRestrictedError),
        (403, "Upgrade to Power to use this endpoint", PlanRestrictedError),
        (500, "boom", None),
    ],
)
def test_classify(status: int, detail: str, error: type[Exception] | None) -> None:
    result = parse.classify(httpx.Response(status, json={"detail": detail}))
    assert (type(result) if result else None) is error
    assert parse.classify(httpx.Response(403, text="<html>")) is None


# --- provider behaviour ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_token_is_a_header_never_in_url_or_errors() -> None:
    p, seen = make(lambda r: httpx.Response(401, json={"detail": "Invalid token."}))
    with pytest.raises(AuthError) as info:
        await p.reference_profile(SymbolRequest(symbol="AAPL"))
    assert seen[0].headers["authorization"] == "Token test-key"
    assert "test-key" not in str(seen[0].url) and "test-key" not in str(info.value)
    health = await p.healthcheck()
    assert not health.ok


@pytest.mark.asyncio
async def test_news_permission_error_is_plan_restricted() -> None:
    p, _ = make(lambda r: httpx.Response(403, json={"detail": "You do not have permission"}))
    with pytest.raises(PlanRestrictedError):
        await p.news_headlines(NewsRequest())


@pytest.mark.asyncio
async def test_share_class_symbols_and_quote_batching() -> None:
    p, seen = make(ok([]))
    with pytest.raises(NotFoundError):
        await p.quotes_snapshot(QuotesRequest(symbols=[f"S{i}" for i in range(150)] + ["brk.b"]))
    assert len(seen) == 2
    assert seen[1].url.params["tickers"].endswith("BRK-B")


@pytest.mark.asyncio
async def test_range_and_not_found_paths() -> None:
    p, seen = make(ok([row("2020-08-31", 1, split=4.0)]))
    splits = await p.corporate_splits(SymbolRangeRequest(symbol="AAPL", start=date(2020, 1, 1)))
    assert len(splits) == 1 and seen[0].url.params["startDate"] == "2020-01-01"

    p, _ = make(ok([]))
    with pytest.raises(NotFoundError):
        await p.bars_daily(BarsRequest(symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 1, 2)))
    with pytest.raises(NotFoundError):
        await p.reference_profile(SymbolRequest(symbol="AAPL"))
    p, _ = make(ok({"unexpected": True}))
    assert not (await p.healthcheck()).ok

    p, seen = make(ok([{"id": 1, "title": "T", "url": "https://example.com/a",
                        "publishedDate": "2026-11-19T10:00:00Z"}]))  # fmt: skip
    since = datetime(2026, 11, 20, tzinfo=UTC)
    assert await p.news_headlines(NewsRequest(since=since)) == []
    assert seen[0].url.params["startDate"] == "2026-11-20"


@pytest.mark.asyncio
async def test_server_error_is_provider_error() -> None:
    p, _ = make(lambda r: httpx.Response(500, json={"detail": "boom"}))
    with pytest.raises(ProviderError):
        await p.bars_daily(BarsRequest(symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 1, 2)))
