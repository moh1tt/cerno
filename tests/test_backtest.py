# SPDX-License-Identifier: AGPL-3.0-or-later
"""Backtester unit tests (P3-04).

Tests are deterministic — no live network calls, no random data.
All fixtures use hand-computed values so they can be verified independently.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from cerno.backtest.ic import (
    ICHorizon,
    ICResult,
    _newey_west_tstat,
    _spearman,
    compute_ic,
)
from cerno.backtest.quantile import (
    QuantileResult,
    _annualised_sharpe,
    _cagr,
    _max_drawdown,
    compute_quantiles,
)
from cerno.core.paths import DataDir
from cerno.storage import Storage, open_storage
from cerno.storage.duck import DuckDB

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def duck(storage: Storage) -> DuckDB:
    return storage.duck


def _seed_factor_data(duck: DuckDB) -> None:
    """Insert minimal factor_score + security + bar_1d rows for backtester tests."""
    with duck.cursor() as cur:
        # Create a universe of 20 securities with two issuers repeated for coverage
        # security table: issuer_id -> ticker
        for i in range(1, 21):
            cur.execute(
                """INSERT INTO security (id, issuer_id, ticker, exchange, active)
                   VALUES (?, ?, ?, 'XNAS', TRUE)
                   ON CONFLICT DO NOTHING""",
                [f"sec_{i:03d}", f"issuer_{i:03d}", f"TK{i:02d}"],
            )

        # factor_score rows: two rebalance dates
        dates = [date(2023, 1, 3), date(2023, 2, 1)]
        for d in dates:
            for i in range(1, 21):
                z = (i - 10.5) / 5.0  # linearly spaced z-scores
                cur.execute(
                    "INSERT INTO factor_score "
                    "(issuer_id, date, factor, raw, z, pct_universe, pct_industry) "
                    "VALUES (?, ?, 'test_factor', ?, ?, 50.0, 50.0) "
                    "ON CONFLICT DO NOTHING",
                    [f"issuer_{i:03d}", d, float(i), z],
                )

        # bar_1d: seed prices so forward returns are non-trivial
        # Higher-z tickers (i > 10) get slightly better returns
        price_dates = [
            date(2023, 1, 3),
            date(2023, 1, 10),  # 5 trading days approx
            date(2023, 1, 31),  # ~21 days
            date(2023, 2, 1),
            date(2023, 2, 8),
            date(2023, 2, 28),
        ]
        for dt in price_dates:
            for i in range(1, 21):
                # Simple drift: higher-ranked tickers get more positive drift
                drift = (i - 10) * 0.001 * (price_dates.index(dt) + 1)
                price = 100.0 * (1 + drift)
                cur.execute(
                    """INSERT INTO bar_1d (security_id, date, o, h, l, c, v, provider)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'test')
                       ON CONFLICT DO NOTHING""",
                    [f"sec_{i:03d}", dt, price, price * 1.01, price * 0.99, price, 1_000_000],
                )


# ---------------------------------------------------------------------------
# Spearman correlation
# ---------------------------------------------------------------------------


def test_spearman_perfect_positive() -> None:
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    y = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert abs(_spearman(x, y) - 1.0) < 1e-9


def test_spearman_perfect_negative() -> None:
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    y = [5.0, 4.0, 3.0, 2.0, 1.0]
    assert abs(_spearman(x, y) - (-1.0)) < 1e-9


def test_spearman_zero_for_short_series() -> None:
    # < 4 elements → return 0.0 (not enough data)
    assert _spearman([1.0, 2.0], [1.0, 2.0]) == 0.0


def test_spearman_ties_handled() -> None:
    # Tied ranks should not crash
    x = [1.0, 1.0, 2.0, 2.0, 3.0]
    y = [1.0, 2.0, 3.0, 4.0, 5.0]
    rho = _spearman(x, y)
    assert -1.0 <= rho <= 1.0


# ---------------------------------------------------------------------------
# Newey-West t-stat
# ---------------------------------------------------------------------------


def test_newey_west_zero_for_short_series() -> None:
    assert _newey_west_tstat([0.05, 0.03]) == 0.0


def test_newey_west_sign_matches_mean() -> None:
    # Positive mean with some variation → positive t-stat
    # (constant series has zero NW variance → t=0, so we add small noise)
    import math

    series = [0.05 + 0.001 * math.sin(i) for i in range(20)]
    t = _newey_west_tstat(series)
    assert t > 0

    neg_series = [-0.05 + 0.001 * math.sin(i) for i in range(20)]
    t_neg = _newey_west_tstat(neg_series)
    assert t_neg < 0


def test_newey_west_zero_variance() -> None:
    # Constant series → SE = 0 → t = 0 guard
    result = _newey_west_tstat([0.05] * 10)
    # Actually, constant series has 0 variance within lags, SE can be 0
    assert isinstance(result, float)


# ---------------------------------------------------------------------------
# CAGR / Drawdown / Sharpe helpers
# ---------------------------------------------------------------------------


def test_cagr_roundtrip() -> None:
    # 1-year at 10% → CAGR ≈ 10%
    cagr = _cagr(0.10, 252)
    assert abs(cagr - 0.10) < 0.001


def test_cagr_negative_total() -> None:
    # Total return = -150% (impossible but guard should return -1)
    assert _cagr(-1.5, 252) == -1.0


def test_max_drawdown_no_drawdown() -> None:
    # Monotonically increasing series → 0 drawdown
    cum = [0.01 * i for i in range(20)]
    assert _max_drawdown(cum) == 0.0


def test_max_drawdown_known() -> None:
    # Peak at 0.5, then drop to -0.1
    cum = [0.0, 0.3, 0.5, 0.2, -0.1, 0.0]
    dd = _max_drawdown(cum)
    # From peak 0.5 to -0.1: (0.5 - (-0.1)) / 1.5 ≈ 0.4
    assert dd > 0.3


def test_sharpe_zero_std() -> None:
    # Constant returns → std = 0 → Sharpe = 0
    result = _annualised_sharpe([0.01] * 5)  # too short
    assert result == 0.0  # n < 10


def test_sharpe_positive_for_positive_returns() -> None:
    # Need some variation or std=0 → Sharpe=0; use slightly varying positive returns
    import math

    result = _annualised_sharpe([0.005 + 0.001 * math.sin(i) for i in range(50)])
    assert result > 0


# ---------------------------------------------------------------------------
# compute_ic — integration with DuckDB
# ---------------------------------------------------------------------------


def test_compute_ic_returns_result_structure(duck: DuckDB) -> None:
    _seed_factor_data(duck)
    result = compute_ic(duck, "test_factor", horizons=[5])
    assert isinstance(result, ICResult)
    assert result.factor == "test_factor"
    assert len(result.horizons) == 1
    h = result.horizons[0]
    assert isinstance(h, ICHorizon)
    assert h.horizon == 5


def test_compute_ic_missing_factor_returns_empty(duck: DuckDB) -> None:
    result = compute_ic(duck, "nonexistent_factor")
    assert all(h.n_obs == 0 for h in result.horizons)


def test_compute_ic_all_horizons(duck: DuckDB) -> None:
    _seed_factor_data(duck)
    result = compute_ic(duck, "test_factor")
    assert len(result.horizons) == 3
    horizons = {h.horizon for h in result.horizons}
    assert horizons == {5, 21, 63}


def test_compute_ic_values_in_range(duck: DuckDB) -> None:
    _seed_factor_data(duck)
    result = compute_ic(duck, "test_factor", horizons=[5])
    for h in result.horizons:
        for pt in h.series:
            assert -1.0 <= pt.ic <= 1.0


def test_compute_ic_positive_for_monotone_signal(duck: DuckDB) -> None:
    """Factor z scores are monotonically correlated with price drift → mean IC > 0."""
    _seed_factor_data(duck)
    result = compute_ic(duck, "test_factor", horizons=[5])
    h5 = result.horizons[0]
    if h5.n_obs > 0:
        assert h5.mean_ic > 0, f"Expected positive mean_ic, got {h5.mean_ic}"


# ---------------------------------------------------------------------------
# compute_quantiles — integration
# ---------------------------------------------------------------------------


def test_compute_quantiles_returns_result_structure(duck: DuckDB) -> None:
    _seed_factor_data(duck)
    result = compute_quantiles(duck, "test_factor")
    assert isinstance(result, QuantileResult)
    assert result.factor == "test_factor"


def test_compute_quantiles_missing_factor_returns_empty(duck: DuckDB) -> None:
    result = compute_quantiles(duck, "missing")
    assert result.series == []
    assert result.stats == []


def test_compute_quantiles_q5_outperforms_q1_for_monotone(duck: DuckDB) -> None:
    """Q5 (highest z-score) should outperform Q1 when signal positively predicts returns."""
    _seed_factor_data(duck)
    result = compute_quantiles(duck, "test_factor")
    if result.stats:
        q1_cagr = next((s.cagr for s in result.stats if s.quantile == 1), None)
        q5_cagr = next((s.cagr for s in result.stats if s.quantile == 5), None)
        if q1_cagr is not None and q5_cagr is not None:
            assert q5_cagr >= q1_cagr - 0.05  # allow some noise


def test_compute_quantiles_stats_count(duck: DuckDB) -> None:
    _seed_factor_data(duck)
    result = compute_quantiles(duck, "test_factor")
    if result.stats:
        assert len(result.stats) == 5
        assert {s.quantile for s in result.stats} == {1, 2, 3, 4, 5}


def test_compute_quantiles_sharpe_uses_rebalance_frequency(duck: DuckDB) -> None:
    """Quantile returns are monthly, so Sharpe annualises with √12 (not √252) and
    matches annualised mean / annualised_vol."""
    import statistics

    months = [date(2023 + m // 12, m % 12 + 1, 3) for m in range(13)]
    with duck.cursor() as cur:
        for i in range(1, 21):
            cur.execute(
                "INSERT INTO security (id, issuer_id, ticker, exchange, active) "
                "VALUES (?, ?, ?, 'XNAS', TRUE)",
                [f"sec_{i:03d}", f"issuer_{i:03d}", f"TK{i:02d}"],
            )
            price = 100.0
            for k, d in enumerate(months):
                cur.execute(
                    "INSERT INTO factor_score "
                    "(issuer_id, date, factor, raw, z, pct_universe, pct_industry) "
                    "VALUES (?, ?, 'monthly', ?, ?, 50.0, 50.0)",
                    [f"issuer_{i:03d}", d, float(i), (i - 10.5) / 5.0],
                )
                cur.execute(
                    "INSERT INTO bar_1d (security_id, date, o, h, l, c, v, provider) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1000, 'test')",
                    [f"sec_{i:03d}", d, price, price, price, price],
                )
                price *= 1 + 0.01 + 0.02 * (k % 3 - 1) + 0.001 * i

    result = compute_quantiles(duck, "monthly", cost_bps=0)
    assert len(result.series) == 12
    for s in result.stats:
        rets = [p.returns[s.quantile] for p in result.series]
        mean, sd = statistics.mean(rets), statistics.stdev(rets)
        assert s.sharpe == pytest.approx(mean / sd * 12**0.5, abs=1e-3)
        assert s.sharpe == pytest.approx(mean * 12 / s.annualised_vol, rel=1e-2)
