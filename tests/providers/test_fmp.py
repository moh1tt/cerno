# SPDX-License-Identifier: AGPL-3.0-or-later
"""FMP plugin: contract kit on synthetic fixtures, plus parsing and behaviour edge cases.

Fixtures: `uv run python tests/fixtures/synthetic/fmp.py` (invented values).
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
    RateLimitedError,
)
from cerno.plugin_sdk.schemas import (
    Adjustment,
    BarsRequest,
    DateRangeRequest,
    FundamentalsRequest,
    NewsRequest,
    PeriodType,
    QuotesRequest,
    SearchRequest,
    SymbolRangeRequest,
    SymbolRequest,
)
from cerno.plugin_sdk.testing import FixedClock, ProviderContract
from cerno.providers.builtin.fmp import FmpConfig, FmpProvider, parse

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes" / "fmp"
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
CONFIG = FmpConfig(api_key=SecretStr("test-key"))


class TestFmpContract(ProviderContract):
    provider_cls = FmpProvider
    config = CONFIG
    cassette_dir = CASSETTES
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.FUNDAMENTALS_STATEMENTS: FundamentalsRequest(symbol="AAPL"),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["AAPL", "msft"]),
        Capability.BARS_DAILY: BarsRequest(
            symbol="AAPL", start=date(2026, 11, 2), end=date(2026, 11, 6)
        ),
        Capability.NEWS_HEADLINES: NewsRequest(symbols=["AAPL"], limit=5),
        Capability.CALENDAR_EARNINGS: DateRangeRequest(
            start=date(2026, 11, 16), end=date(2026, 11, 27)
        ),
        Capability.ESTIMATES_CONSENSUS: SymbolRequest(symbol="AAPL"),
        Capability.CORPORATE_SPLITS: SymbolRangeRequest(symbol="AAPL"),
        Capability.CORPORATE_DIVIDENDS: SymbolRangeRequest(symbol="AAPL"),
    }


def make(
    handler: Callable[[httpx.Request], httpx.Response],
) -> tuple[FmpProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    ctx = ProviderContext(
        http=httpx.AsyncClient(transport=httpx.MockTransport(record)), clock=FixedClock(NOW)
    )
    return FmpProvider(CONFIG, ctx), seen


def ok(body: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _r: httpx.Response(200, json=body)


# --- parsing -----------------------------------------------------------------------------


def test_statement_facts_map_to_gaap_with_pit_and_signs() -> None:
    rows = [{"date": "2026-09-27", "period": "FY", "fiscalYear": "2026", "reportedCurrency": "USD",
             "acceptedDate": "2026-10-30 18:04:43", "revenue": 100.0, "eps": 1.5,
             "capitalExpenditure": -7.0, "ebitda": 9.0}]  # fmt: skip
    flows = parse.statement_facts(rows, {**parse.INCOME, **parse.CASH_FLOW}, instant=False)
    by = {f.concept: f for f in flows}
    assert set(by) == {
        "us-gaap:Revenues",
        "us-gaap:EarningsPerShareBasic",
        "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
    }  # EBITDA has no GAAP tag: left out
    assert by["us-gaap:PaymentsToAcquirePropertyPlantAndEquipment"].value == 7.0
    assert by["us-gaap:EarningsPerShareBasic"].unit == "USD/shares"
    rev = by["us-gaap:Revenues"]
    assert rev.period_type is PeriodType.ANNUAL and rev.fiscal_year == 2026 and rev.form == "10-K"
    assert rev.filed_at == datetime(2026, 10, 30, 22, 4, 43, tzinfo=UTC)  # 18:04 EDT


def test_filing_date_fallback_is_end_of_day_new_york() -> None:
    rows = [{"date": "2026-03-28", "period": "Q2", "filingDate": "2026-05-01", "revenue": 1.0}]
    [fact] = parse.statement_facts(rows, parse.INCOME, instant=False)
    assert fact.period_type is PeriodType.QUARTERLY and fact.form == "10-Q"
    assert fact.filed_at == datetime(2026, 5, 2, 3, 59, 59, tzinfo=UTC)
    assert (
        parse.statement_facts([{"date": "2026-03-28", "period": "Q2"}], parse.INCOME, instant=False)
        == []
    )


@pytest.mark.parametrize(
    ("message", "error"),
    [
        ("Limit Reach . Please upgrade your plan", RateLimitedError),
        ("Invalid API KEY. Feel free to create a Free API Key", AuthError),
        (
            "Restricted Endpoint: This endpoint is not available under your current subscription",
            PlanRestrictedError,
        ),
        ("Something odd", ProviderError),
    ],
)
def test_error_message_bodies(message: str, error: type[Exception]) -> None:
    with pytest.raises(error):
        parse.check({"Error Message": message})
    assert parse.check([{"ok": 1}]) == [{"ok": 1}]


def test_bars_sorted_oldest_first_and_total_return() -> None:
    ohl = {"adjOpen": 1, "adjHigh": 2, "adjLow": 0.5, "volume": 9}
    rows = [
        {"date": "2026-11-03", **ohl, "adjClose": 1.5},
        {"date": "2026-11-02", **ohl, "adjClose": 1.4},
        {"date": "2026-11-04", "adjOpen": None},
    ]
    out = parse.bars(rows, adjusted=True)
    assert [b.adj_close for b in out] == [1.4, 1.5]


def test_search_keeps_us_exchanges() -> None:
    rows = [{"symbol": "AAPL", "exchange": "NASDAQ"}, {"symbol": "AAPL.NE", "exchange": "NEO"}]
    assert [r.symbol for r in parse.search(rows, 5)] == ["AAPL"]


# --- provider behaviour ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_key_is_a_query_parameter_never_in_errors() -> None:
    p, seen = make(lambda r: httpx.Response(401, json={"Error Message": "Invalid API KEY"}))
    with pytest.raises(AuthError) as info:
        await p.reference_profile(SymbolRequest(symbol="AAPL"))
    assert seen[0].url.params["apikey"] == "test-key"
    assert "test-key" not in str(info.value)
    assert not (await p.healthcheck()).ok


@pytest.mark.asyncio
async def test_payment_required_is_plan_restricted() -> None:
    p, _ = make(lambda r: httpx.Response(402, json={"Error Message": "Restricted Endpoint"}))
    with pytest.raises(PlanRestrictedError):
        await p.fundamentals_statements(
            FundamentalsRequest(symbol="AAPL", period=PeriodType.QUARTERLY)
        )


@pytest.mark.asyncio
async def test_statement_period_selection() -> None:
    p, seen = make(ok([]))
    with pytest.raises(NotFoundError):
        await p.fundamentals_statements(
            FundamentalsRequest(symbol="AAPL", period=PeriodType.INSTANT)
        )
    assert [r.url.path.rsplit("/", 1)[-1] for r in seen] == ["balance-sheet-statement"]
    seen.clear()
    with pytest.raises(NotFoundError):
        await p.fundamentals_statements(
            FundamentalsRequest(symbol="AAPL", period=PeriodType.QUARTERLY)
        )
    assert {r.url.params["period"] for r in seen} == {"quarter"}
    assert len(seen) == 2
    with pytest.raises(NotFoundError):
        await p.fundamentals_statements(FundamentalsRequest(symbol="AAPL", period=PeriodType.TTM))


@pytest.mark.asyncio
async def test_concept_filter() -> None:
    row = {
        "date": "2026-09-27",
        "period": "FY",
        "filingDate": "2026-10-31",
        "revenue": 5.0,
        "netIncome": 1.0,
    }
    p, _ = make(ok([row]))
    facts = await p.fundamentals_statements(
        FundamentalsRequest(symbol="AAPL", period=PeriodType.ANNUAL, concepts=["us-gaap:Revenues"])
    )
    assert {f.concept for f in facts} == {"us-gaap:Revenues"}


@pytest.mark.asyncio
async def test_bars_adjustment_endpoints() -> None:
    p, seen = make(ok([]))
    for adjust in Adjustment:
        with pytest.raises(NotFoundError):
            await p.bars_daily(
                BarsRequest(
                    symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 1, 2), adjust=adjust
                )
            )
    assert [r.url.path.split("/stable/")[1] for r in seen] == [
        "historical-price-eod/non-split-adjusted",
        "historical-price-eod/full",
        "historical-price-eod/dividend-adjusted",
    ]


@pytest.mark.asyncio
async def test_market_news_earnings_filter_and_ranges() -> None:
    p, seen = make(
        ok([{"symbol": "A", "date": "2026-11-18"}, {"symbol": "B", "date": "2026-11-19"}])
    )
    events = await p.calendar_earnings(
        DateRangeRequest(start=date(2026, 11, 16), end=date(2026, 11, 27), symbols=["b"])
    )
    assert [e.symbol for e in events] == ["B"]

    p, seen = make(
        ok([{"publishedDate": "2026-11-20 09:00:00", "title": "T", "url": "https://example.com/x"}])
    )
    items = await p.news_headlines(NewsRequest(since=datetime(2026, 11, 21, tzinfo=UTC)))
    assert seen[0].url.path.endswith("news/general-latest") and items == []

    p, _ = make(ok([{"date": "2014-06-09", "numerator": 7, "denominator": 1},
                    {"date": "2020-08-31", "numerator": 4, "denominator": 1}]))  # fmt: skip
    splits = await p.corporate_splits(SymbolRangeRequest(symbol="AAPL", start=date(2015, 1, 1)))
    assert [s.numerator for s in splits] == [4]
