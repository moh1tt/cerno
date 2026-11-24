# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cerno Snapshot (EQ-2): insight templates against hand-computed values, the pick rule,
point-in-time loading and the endpoint on demo data."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cerno.bars.store import write_daily
from cerno.core.paths import DataDir
from cerno.plugin_sdk.schemas import Bar
from cerno.quant import insights as qi
from cerno.securities.resolve import Found
from cerno.securities.snapshot import snapshot
from cerno.storage import Storage, open_storage

ISSUER, SEC = "iss_s", "sec_s"
NOW = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)
FOUND = Found(SEC, "TEST", ISSUER)


def test_trend_reports_a_recent_cross() -> None:
    # 260 sessions falling, then a sharp rise: the 50-day crosses the 200-day.
    closes = [200.0 - i * 0.2 for i in range(260)] + [148.0 + i * 3 for i in range(40)]
    insight = qi.trend(closes)
    assert insight is not None and insight.id == "sma_cross"
    assert insight.tone is qi.Tone.POSITIVE and "crossed above" in insight.text
    assert insight.evidence.tab == "chart" and insight.evidence.indicators == ("sma:50", "sma:200")


def test_trend_streak_above_the_200_day() -> None:
    closes = [100.0] * 199 + [110.0] * 10  # SMA200 ends at 100.5, the last 10 closes above
    insight = qi.trend(closes)
    assert insight is not None and insight.id == "sma200_streak"
    assert "above it for 10 sessions straight" in insight.text
    assert qi.trend([100.0] * 250) is None  # on the average: nothing to say
    assert qi.trend([100.0] * 150) is None  # not enough history


def test_range_position() -> None:
    near = qi.range_position(99.0, 50.0, 100.0)
    assert near is not None and near.id == "near_high" and "1.0% of its 52-week high" in near.text
    low = qi.range_position(51.0, 50.0, 100.0)
    assert low is not None and low.id == "near_low" and low.tone is qi.Tone.NEGATIVE
    deep = qi.range_position(60.0, 50.0, 100.0)
    assert deep is not None and deep.text.startswith("40% below its 52-week high")
    assert qi.range_position(90.0, 50.0, 100.0) is None  # unremarkable


def test_relative_return_and_rsi_and_volume() -> None:
    rel = qi.relative_return(0.24, 0.15, "SPY")
    assert rel.text == "Up 24.0% over 12 months with dividends, 9.0 points ahead of SPY"
    assert rel.evidence.compare == ("SPY",) and rel.evidence.range == "1Y"
    behind = qi.relative_return(-0.05, 0.10, "SPY")
    assert behind.tone is qi.Tone.NEGATIVE and "15.0 points behind" in behind.text

    rising = [float(i) for i in range(1, 40)]
    rsi = qi.momentum(rising)
    assert rsi is not None and "RSI(14) at 100" in rsi.text
    assert qi.momentum([100.0, 101.0] * 20) is None

    spike = qi.volume_spike(date(2026, 11, 20), [100.0] * 63 + [250.0])
    assert (
        spike is not None and spike.text == "Traded 2.5× its 3-month average volume on Nov 20, 2026"
    )
    assert qi.volume_spike(date(2026, 11, 20), [100.0] * 63 + [150.0]) is None


def test_revenue_growth_and_margin_change() -> None:
    quarters = [
        qi.QuarterValues(date(2025, 9, 27), 100.0, 40.0),
        qi.QuarterValues(date(2026, 6, 27), 110.0, 45.0),
        qi.QuarterValues(date(2026, 9, 26), 120.0, 51.0),
    ]
    growth = qi.revenue_growth(quarters)
    assert growth is not None
    assert growth.text == "Revenue grew 20.0% year over year in the quarter ended Sep 26, 2026"
    margin = qi.margin_change(quarters)
    assert margin is not None and margin.values["change_bps"] == pytest.approx(250)  # 42.5 - 40
    assert margin.text.startswith("Gross margin expanded 250 bps year over year to 42.5%")
    # No quarter a year earlier: nothing to compare.
    assert qi.revenue_growth(quarters[1:]) is None
    banks = [qi.QuarterValues(q.end, q.revenue, None) for q in quarters]
    assert qi.margin_change(banks) is None


def test_pick_takes_three_with_at_most_two_per_category() -> None:
    def make(i: str, cat: qi.Category, score: float) -> qi.Insight:
        return qi.Insight(i, cat, qi.Tone.NEUTRAL, i, score, qi.Evidence("chart"))

    picked = qi.pick([
        make("a", qi.Category.TREND, 0.9), make("b", qi.Category.TREND, 0.8),
        make("c", qi.Category.TREND, 0.7), None, make("d", qi.Category.FUNDAMENTALS, 0.3),
        make("e", qi.Category.ACTIVITY, 0.2),
    ])  # fmt: skip
    assert [p.id for p in picked] == ["a", "b", "d"]


# --- point in time ---------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    with opened.duck.cursor() as cur:
        cur.execute("INSERT INTO issuer (id, name) VALUES (?, 'Test Co')", [ISSUER])
        cur.execute(
            "INSERT INTO security (id, issuer_id, ticker, active) VALUES (?, ?, 'TEST', true)",
            [SEC, ISSUER],
        )
    yield opened
    opened.close()


def _bars(storage: Storage) -> None:
    start = NOW.date() - timedelta(days=300)
    bars = [
        Bar(ts=datetime.combine(start + timedelta(days=i), datetime.min.time(), UTC),
            open=100, high=101, low=99, close=100, volume=1000.0)
        for i in range(301)
        if (start + timedelta(days=i)).weekday() < 5
    ]  # fmt: skip
    write_daily(storage.duck, SEC, "px", bars, NOW)


def _revenue(storage: Storage, end: date, value: float, filed: datetime) -> None:
    with storage.duck.cursor() as cur:
        cur.execute(
            "INSERT INTO fundamental_fact (issuer_id, concept, period_type, period_start, "
            "period_end, value, unit, filed_at, accession, provider, form) "
            "VALUES (?, 'revenue', 'quarterly', ?, ?, ?, 'USD', ?, ?, 'sec_edgar', '10-Q')",
            [ISSUER, end - timedelta(days=90), end, value, filed, f"A{end}"],
        )


def test_snapshot_from_stored_data(storage: Storage) -> None:
    _bars(storage)
    _revenue(storage, date(2025, 9, 27), 100.0, datetime(2025, 10, 30, tzinfo=UTC))
    _revenue(storage, date(2026, 9, 26), 130.0, datetime(2026, 10, 30, tzinfo=UTC))
    snap = snapshot(storage.duck, FOUND, NOW)
    ids = [i.id for i in snap.insights]
    assert snap.as_of == date(2026, 11, 20)
    assert ids == ["revenue_growth", "near_high"]  # flat prices: no trend, no RSI extreme


@settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(filed_days_after=st.integers(min_value=-20, max_value=20))
def test_snapshot_is_point_in_time(storage: Storage, filed_days_after: int) -> None:
    """A filing counts only once public at `as_of` (CLAUDE.md rule 5)."""
    with storage.duck.cursor() as cur:
        cur.execute("DELETE FROM fundamental_fact")
        cur.execute("DELETE FROM bar_1d")
    _bars(storage)
    _revenue(storage, date(2025, 9, 27), 100.0, datetime(2025, 10, 30, tzinfo=UTC))
    filed = NOW + timedelta(days=filed_days_after)
    _revenue(storage, date(2026, 9, 26), 130.0, filed)
    ids = [i.id for i in snapshot(storage.duck, FOUND, NOW).insights]
    assert ("revenue_growth" in ids) == (filed <= NOW)
    # Bars after `as_of` are not seen either.
    earlier = snapshot(storage.duck, FOUND, NOW - timedelta(days=30))
    assert earlier.as_of is not None and earlier.as_of <= (NOW - timedelta(days=30)).date()


def test_snapshot_endpoint_on_demo(client: TestClient) -> None:
    r = client.get("/api/v1/securities/AAPL/snapshot")
    assert r.status_code == 200, r.text
    body = r.json()
    data = body["data"]
    assert data["symbol"] == "AAPL" and data["as_of"]
    assert 1 <= len(data["insights"]) <= 3
    scores = [i["score"] for i in data["insights"]]
    assert scores == sorted(scores, reverse=True)
    for insight in data["insights"]:
        assert insight["text"] and insight["evidence"]["tab"] in {"chart", "overview", "financials"}
    assert body["meta"]["missing_capabilities"] == []
    assert client.get("/api/v1/securities/ZZZZQ/snapshot").status_code == 404
