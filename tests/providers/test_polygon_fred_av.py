# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (inline vendor-shaped rows read best one record per line)
"""Polygon, FRED and Alpha Vantage plugins: contract kit on synthetic fixtures, plus
parsing and behaviour edge cases.

Fixtures: `uv run python tests/fixtures/synthetic/{polygon,fred,alphavantage}.py`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    AuthError,
    Capability,
    NotFoundError,
    PlanRestrictedError,
    Provider,
    ProviderContext,
    ProviderError,
    RateLimitedError,
)
from cerno.plugin_sdk.schemas import (
    Adjustment,
    BarsRequest,
    FundamentalsRequest,
    MacroRequest,
    NewsRequest,
    PeriodType,
    QuotesRequest,
    SearchRequest,
    SymbolRangeRequest,
    SymbolRequest,
)
from cerno.plugin_sdk.testing import FixedClock, ProviderContract
from cerno.providers.builtin.alphavantage import AlphaVantageConfig, AlphaVantageProvider
from cerno.providers.builtin.alphavantage import parse as av
from cerno.providers.builtin.fred import FredConfig, FredProvider
from cerno.providers.builtin.fred.provider import classify as fred_classify
from cerno.providers.builtin.polygon import PolygonConfig, PolygonProvider
from cerno.providers.builtin.polygon import parse as poly

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes"
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
KEY = SecretStr("test-key")
BARS = BarsRequest(symbol="AAPL", start=date(2026, 11, 2), end=date(2026, 11, 6))


class TestFredContract(ProviderContract):
    provider_cls = FredProvider
    config = FredConfig(api_key=KEY)
    cassette_dir = CASSETTES / "fred"
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.MACRO_SERIES: MacroRequest(
            series_id="dgs10", start=date(2026, 11, 16), end=date(2026, 11, 20)
        ),
    }


class TestPolygonContract(ProviderContract):
    provider_cls = PolygonProvider
    config = PolygonConfig(api_key=KEY)
    cassette_dir = CASSETTES / "polygon"
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.BARS_DAILY: BARS,
        Capability.CORPORATE_SPLITS: SymbolRangeRequest(symbol="AAPL"),
        Capability.CORPORATE_DIVIDENDS: SymbolRangeRequest(symbol="AAPL"),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.NEWS_HEADLINES: NewsRequest(symbols=["AAPL"], limit=5),
    }


class TestAlphaVantageContract(ProviderContract):
    provider_cls = AlphaVantageProvider
    config = AlphaVantageConfig(api_key=KEY)
    cassette_dir = CASSETTES / "alphavantage"
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.FUNDAMENTALS_STATEMENTS: FundamentalsRequest(symbol="AAPL"),
        Capability.BARS_DAILY: BarsRequest(
            symbol="AAPL", start=date(2026, 11, 2), end=date(2026, 11, 6), adjust=Adjustment.RAW
        ),
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["AAPL"]),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.NEWS_HEADLINES: NewsRequest(symbols=["AAPL"], limit=5),
    }


def make[P: Provider](
    cls: type[P], config: BaseModel, handler: Callable[[httpx.Request], httpx.Response]
) -> tuple[P, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    ctx = ProviderContext(
        http=httpx.AsyncClient(transport=httpx.MockTransport(record)), clock=FixedClock(NOW)
    )
    return cls(config, ctx), seen


def ok(body: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _r: httpx.Response(200, json=body)


# --- FRED --------------------------------------------------------------------------------


def test_fred_missing_values_and_errors() -> None:
    from cerno.providers.builtin.fred.provider import observations

    out = observations({"observations": [{"date": "2026-11-18", "value": "."},
                                         {"date": "bad", "value": "1"},
                                         {"date": "2026-11-19", "value": "4.2"}]})  # fmt: skip
    assert [(o.date, o.value) for o in out] == [
        (date(2026, 11, 18), None),
        (date(2026, 11, 19), 4.2),
    ]
    bad_key = httpx.Response(400, json={"error_code": 400, "error_message": "Bad Request.  The value for variable api_key is not registered."})  # fmt: skip
    assert isinstance(fred_classify(bad_key), AuthError)
    missing = httpx.Response(
        400, json={"error_message": "Bad Request.  The series does not exist."}
    )
    assert isinstance(fred_classify(missing), NotFoundError)
    assert fred_classify(httpx.Response(500, text="oops")) is None


@pytest.mark.asyncio
async def test_fred_rejects_odd_series_ids_without_a_request() -> None:
    p, seen = make(FredProvider, FredConfig(api_key=KEY), ok({}))
    with pytest.raises(NotFoundError):
        await p.macro_series(MacroRequest(series_id="../series?x=1"))
    assert seen == []
    p, _ = make(FredProvider, FredConfig(api_key=KEY),
                lambda r: httpx.Response(400, json={"error_message": "api_key is not registered"}))  # fmt: skip
    with pytest.raises(AuthError):
        await p.macro_series(MacroRequest(series_id="DGS10"))
    assert not (await p.healthcheck()).ok


# --- Polygon -----------------------------------------------------------------------------


def test_polygon_daily_bars_use_new_york_session_date() -> None:
    # 2026-11-02 00:00 EST is 05:00 UTC on the same date; 2026-07-01 00:00 EDT is 04:00 UTC.
    rows = [{"t": 1_782_878_400_000, "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 9},
            {"t": "bad", "o": 1, "h": 1, "l": 1, "c": 1}]  # fmt: skip
    [bar] = poly.daily_bars(rows)
    assert bar.ts == datetime(2026, 7, 1, tzinfo=UTC)


@pytest.mark.asyncio
async def test_polygon_auth_header_adjustment_and_plan() -> None:
    p, seen = make(PolygonProvider, PolygonConfig(api_key=KEY), ok({"results": []}))
    with pytest.raises(NotFoundError):
        await p.bars_daily(BarsRequest(symbol="brk-b", start=date(2026, 1, 1), end=date(2026, 1, 2),
                                       adjust=Adjustment.RAW))  # fmt: skip
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert "test-key" not in str(seen[0].url)
    assert "/ticker/BRK.B/" in seen[0].url.path and seen[0].url.params["adjusted"] == "false"
    with pytest.raises(NotFoundError):
        await p.bars_daily(BarsRequest(symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 1, 2),
                                       adjust=Adjustment.TOTAL))  # fmt: skip
    assert len(seen) == 1  # no request for an unsupported adjustment

    p, _ = make(PolygonProvider, PolygonConfig(api_key=KEY),
                lambda r: httpx.Response(403, json={"status": "NOT_AUTHORIZED", "message": "upgrade"}))  # fmt: skip
    with pytest.raises(PlanRestrictedError):
        await p.reference_profile(SymbolRequest(symbol="AAPL"))
    assert not (await p.healthcheck()).ok


@pytest.mark.asyncio
async def test_polygon_multi_symbol_news_filters_locally() -> None:
    rows = [{"id": "1", "title": "A", "article_url": "https://e.com/1", "published_utc": "2026-11-20T10:00:00Z", "tickers": ["AAPL"]},
            {"id": "2", "title": "B", "article_url": "https://e.com/2", "published_utc": "2026-11-20T09:00:00Z", "tickers": ["TSLA"]}]  # fmt: skip
    p, seen = make(PolygonProvider, PolygonConfig(api_key=KEY), ok({"results": rows}))
    items = await p.news_headlines(NewsRequest(symbols=["AAPL", "MSFT"],
                                               since=datetime(2026, 11, 19, tzinfo=UTC)))  # fmt: skip
    assert [i.id for i in items] == ["polygon:1"]
    assert "ticker" not in seen[0].url.params
    assert seen[0].url.params["published_utc.gte"] == "2026-11-19T00:00:00Z"


# --- Alpha Vantage -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"Error Message": "the parameter apikey is invalid or missing."}, AuthError),
        (
            {"Information": "Thank you for using Alpha Vantage! This is a premium endpoint."},
            PlanRestrictedError,
        ),
        ({"Information": "Our standard API rate limit is 25 requests per day."}, RateLimitedError),
        ({"Note": "Thank you ... API call frequency is 5 calls per minute"}, RateLimitedError),
        (
            {"Error Message": "Invalid API call. Please retry or visit the documentation"},
            NotFoundError,
        ),
        ({"Information": "Something else"}, ProviderError),
    ],
)
def test_av_message_bodies(body: dict[str, str], error: type[Exception]) -> None:
    with pytest.raises(error):
        av.check(body)
    assert av.check({"Meta Data": {}, "Information": "x", "Time Series (Daily)": {}})


def test_av_statements_pit_deadlines_and_q4() -> None:
    body = {"annualReports": [{"fiscalDateEnding": "2026-09-30", "totalRevenue": "100", "costOfRevenue": "None"}],
            "quarterlyReports": [{"fiscalDateEnding": "2026-09-30", "totalRevenue": "30"},
                                 {"fiscalDateEnding": "2026-06-30", "totalRevenue": "25"}]}  # fmt: skip
    [annual] = av.statement_facts(body, av.INCOME, period=None, instant=False)
    assert annual.filed_at == datetime(2026, 12, 30, 4, 59, 59, tzinfo=UTC)  # +90 d, 23:59:59 EST
    assert annual.form == "10-K" and annual.fiscal_period == "FY"
    q4, q3 = av.statement_facts(body, av.INCOME, period=PeriodType.QUARTERLY, instant=False)
    assert q4.form == "10-K" and q4.period_type is PeriodType.QUARTERLY  # fiscal Q4 is in the 10-K
    assert q3.form == "10-Q" and q3.filed_at == datetime(2026, 8, 15, 3, 59, 59, tzinfo=UTC)
    payments = av.statement_facts({"annualReports": [{"fiscalDateEnding": "2026-09-30",
                                                      "capitalExpenditures": "-7"}]},
                                  av.CASH_FLOW, period=None, instant=False)  # fmt: skip
    assert payments[0].value == 7.0


def test_av_news_time_and_sentiment() -> None:
    body = {"feed": [{"title": "T", "url": "https://e.com/1", "time_published": "20261120T091200",
                      "overall_sentiment_score": 0.2,
                      "ticker_sentiment": [{"ticker": "AAPL", "ticker_sentiment_score": "0.4"}]},
                     {"title": "Bad time", "url": "https://e.com/2", "time_published": "yesterday"}]}  # fmt: skip
    [item] = av.news(body, "AAPL")
    assert item.published_at == datetime(2026, 11, 20, 14, 12, tzinfo=UTC)  # read as New York
    assert item.provider_sentiment == 0.4 and item.symbols == ["AAPL"]
    assert av.news(body, None)[0].provider_sentiment == 0.2


@pytest.mark.asyncio
async def test_av_bars_adjustment_and_outputsize() -> None:
    p, seen = make(AlphaVantageProvider, AlphaVantageConfig(api_key=KEY), ok({}))
    with pytest.raises(NotFoundError):
        await p.bars_daily(BARS)  # split-adjusted is premium
    assert seen == []
    with pytest.raises(NotFoundError):
        await p.bars_daily(BarsRequest(symbol="AAPL", start=date(2020, 1, 1), end=date(2020, 2, 1),
                                       adjust=Adjustment.RAW))  # fmt: skip
    assert seen[0].url.params["outputsize"] == "full" and seen[0].url.params["apikey"] == "test-key"


def test_av_quote_strings_and_missing_fields() -> None:
    body = {"Global Quote": {"01. symbol": "aapl", "02. open": "225.1000", "03. high": "229.9000",
                             "04. low": "224.5000", "05. price": "229.4000", "06. volume": "51000000",
                             "07. latest trading day": "2026-11-19", "08. previous close": "228.0000"}}  # fmt: skip
    quote = av.quote(body)
    assert quote is not None
    assert (quote.symbol, quote.last, quote.prev_close, quote.volume) == (
        "AAPL",
        229.4,
        228.0,
        51_000_000.0,
    )
    assert quote.ts == datetime(2026, 11, 19, tzinfo=UTC)  # day only: stamped at midnight UTC
    assert av.quote({"Global Quote": {"01. symbol": "AAPL", "05. price": "None"}}) is None
    assert av.quote({}) is None


@pytest.mark.asyncio
async def test_av_quotes_fanout_and_not_found() -> None:
    p, seen = make(AlphaVantageProvider, AlphaVantageConfig(api_key=KEY), ok({"Global Quote": {}}))
    with pytest.raises(NotFoundError):
        await p.quotes_snapshot(QuotesRequest(symbols=["AAPL"]))
    assert [r.url.params["function"] for r in seen] == ["GLOBAL_QUOTE"]

    body = {"Global Quote": {"01. symbol": "AAPL", "05. price": "229.4000",
                             "07. latest trading day": "2026-11-19"}}  # fmt: skip
    p, seen = make(AlphaVantageProvider, AlphaVantageConfig(api_key=KEY), ok(body))
    quotes = await p.quotes_snapshot(QuotesRequest(symbols=[f"S{i}" for i in range(8)] + ["s0"]))
    assert len(quotes) == 5  # one request per symbol, capped and deduplicated
    assert [r.url.params["symbol"] for r in seen] == ["S0", "S1", "S2", "S3", "S4"]


@pytest.mark.asyncio
async def test_av_statement_period_selection_and_concepts() -> None:
    body = {"annualReports": [{"fiscalDateEnding": "2026-09-30", "totalRevenue": "5", "netIncome": "1",
                               "totalAssets": "9"}]}  # fmt: skip
    p, seen = make(AlphaVantageProvider, AlphaVantageConfig(api_key=KEY), ok(body))
    facts = await p.fundamentals_statements(
        FundamentalsRequest(symbol="AAPL", period=PeriodType.INSTANT)
    )
    assert [r.url.params["function"] for r in seen] == ["BALANCE_SHEET"]
    assert {f.concept for f in facts} == {"us-gaap:Assets"}
    facts = await p.fundamentals_statements(
        FundamentalsRequest(
            symbol="AAPL", period=PeriodType.ANNUAL, concepts=["us-gaap:NetIncomeLoss"]
        )
    )
    assert [f.value for f in facts] == [1.0]
    with pytest.raises(NotFoundError):
        await p.fundamentals_statements(FundamentalsRequest(symbol="AAPL", period=PeriodType.TTM))
