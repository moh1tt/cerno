# SPDX-License-Identifier: AGPL-3.0-or-later
"""Key-stat formulas (EQ-4; methodology §1.2) against hand-computed values."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cerno.quant import stats as q
from cerno.quant.registry import METRICS, Metric, Unit, register


def test_ttm_sums_four_contiguous_quarters() -> None:
    qs = [
        q.Quarter(date(2025, 9, 28), date(2025, 12, 27), 2.40),
        q.Quarter(date(2025, 12, 28), date(2026, 3, 28), 1.65),
        q.Quarter(date(2026, 3, 29), date(2026, 6, 27), 1.57),
        q.Quarter(date(2026, 6, 28), date(2026, 9, 26), 1.85),
    ]
    assert q.ttm(qs) == pytest.approx(7.47)
    # Order of input doesn't matter; older quarters are ignored.
    older = q.Quarter(date(2025, 6, 29), date(2025, 9, 27), 9.99)
    assert q.ttm([qs[2], older, qs[0], qs[3], qs[1]]) == pytest.approx(7.47)


def test_ttm_needs_four_quarters_covering_a_year() -> None:
    qs = [
        q.Quarter(date(2025, 9, 28), date(2025, 12, 27), 1),
        q.Quarter(date(2025, 12, 28), date(2026, 3, 28), 1),
        q.Quarter(date(2026, 6, 28), date(2026, 9, 26), 1),  # Jun quarter missing
    ]
    assert q.ttm(qs) is None
    gap = [*qs, q.Quarter(date(2024, 6, 30), date(2024, 9, 28), 1)]
    assert q.ttm(gap) is None  # four values, but not contiguous


def test_trailing_prefers_a_newer_fiscal_year() -> None:
    quarters = [
        q.Quarter(date(2025, 9, 28), date(2025, 12, 27), 2.84),
        q.Quarter(date(2025, 12, 28), date(2026, 3, 28), 2.01),
        q.Quarter(date(2026, 3, 29), date(2026, 6, 27), 2.02),
    ]
    year = [q.Quarter(date(2025, 9, 28), date(2026, 9, 26), 8.98)]
    assert q.trailing(quarters, year) == 8.98  # fiscal Q4 reported only in the 10-K
    older_year = [q.Quarter(date(2024, 9, 29), date(2025, 9, 27), 7.46)]
    q4 = q.Quarter(date(2025, 6, 29), date(2025, 9, 27), 1.85)
    assert q.trailing([q4, *quarters], older_year) == pytest.approx(8.72)
    # Fiscal year to June, then one quarter: roll the year forward (MSFT shape).
    fy = [q.Quarter(date(2025, 7, 1), date(2026, 6, 30), 17.95)]
    msft = [
        q.Quarter(date(2025, 7, 1), date(2025, 9, 30), 3.72),
        q.Quarter(date(2025, 10, 1), date(2025, 12, 31), 5.16),
        q.Quarter(date(2026, 1, 1), date(2026, 3, 31), 4.27),
        q.Quarter(date(2026, 7, 1), date(2026, 9, 30), 4.92),
    ]
    assert q.trailing(msft, fy) == pytest.approx(17.95 + 4.92 - 3.72)
    # Without the year-ago quarter there's nothing to roll forward with.
    assert q.trailing(msft[1:], fy) is None
    assert q.trailing([], year) == 8.98


def test_range_and_adv() -> None:
    days = [date(2025, 1, 2) + timedelta(days=i) for i in range(400)]
    highs = [100.0 + i for i in range(400)]
    lows = [50.0 + i for i in range(400)]
    lo, hi = q.range_52w(days, highs, lows) or (0, 0)
    # The last 365 days are i = 35..399.
    assert (lo, hi) == (85.0, 499.0)
    assert q.range_52w([], [], []) is None
    assert q.adv([10.0] * 100 + [40.0] * 63) == 40.0
    assert q.adv([1.0] * 19) is None
    assert q.adv([3.0] * 20) == 3.0


def test_multiples() -> None:
    assert q.pe_ttm(200.0, 8.0) == 25.0
    assert q.pe_ttm(200.0, -1.0) is None  # not meaningful on losses
    assert q.pe_ttm(None, 8.0) is None
    assert q.ps_ttm(3.0e12, 4.0e11) == 7.5
    assert q.ps_ttm(3.0e12, 0) is None


def test_dividend_yield_restates_dividends_before_a_split() -> None:
    as_of = date(2026, 11, 20)
    dividends = [
        q.Dividend(date(2025, 11, 1), 9.0),  # more than a year ago: out
        q.Dividend(date(2026, 2, 10), 1.0),  # before a 2-for-1: worth 0.5 a share now
        q.Dividend(date(2026, 8, 10), 0.6),
    ]
    splits = [(date(2026, 6, 1), 2.0)]
    assert q.dividend_yield(55.0, dividends, splits, as_of) == pytest.approx(1.1 / 55.0)
    assert q.dividend_yield(55.0, [], splits, as_of) == 0.0
    assert q.dividend_yield(None, dividends, splits, as_of) is None


def test_weekly_returns_use_each_weeks_last_close() -> None:
    mon = date(2026, 11, 2)
    days = [mon, mon + timedelta(days=4), mon + timedelta(days=7), mon + timedelta(days=11)]
    r = q.weekly_returns(days, [90.0, 100.0, 104.0, 110.0])
    assert r == {mon + timedelta(days=7): pytest.approx(0.10)}


def test_beta_is_shrunk_toward_one() -> None:
    weeks = [date(2024, 1, 1) + timedelta(weeks=i) for i in range(120)]
    market = {w: (0.01 if i % 3 else -0.02) + i * 1e-4 for i, w in enumerate(weeks)}
    stock = {w: 2 * r + 0.001 for w, r in market.items()}  # raw beta exactly 2
    assert q.beta(stock, market) == pytest.approx(0.67 * 2 + 0.33)
    few = dict(list(stock.items())[:51])
    assert q.beta(few, market) is None
    flat = dict.fromkeys(weeks, 0.0)
    assert q.beta(stock, flat) is None


def test_registry() -> None:
    for metric_id in ("market_cap", "pe_ttm", "ps_ttm", "dividend_yield_ttm", "beta_2y"):
        m = METRICS[metric_id]
        assert m.formula and m.description and m.code.startswith("cerno.")
    same = METRICS["pe_ttm"]
    assert register(same) is same  # re-registering the same definition is harmless
    with pytest.raises(ValueError, match="registered twice"):
        register(Metric("pe_ttm", 2, "P/E", Unit.RATIO, "other", "other", "cerno.x"))
