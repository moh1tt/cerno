# SPDX-License-Identifier: AGPL-3.0-or-later
"""Factor engine unit tests (P2-03)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.quant.factors import (
    _COMPOSITE_SUBS,
    _NEGATE,
    _momentum_rows,
    _nth_trading_date,
    compute_factors,
    latest_scores,
    percentile_rank,
    robust_zscore,
)
from cerno.storage import Storage, open_storage
from cerno.storage.duck import DuckDB

# ---------------------------------------------------------------------------
# Normalisation helpers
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


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        yield tc


def test_robust_zscore_basic() -> None:
    # Uniform values → z = 0 for all
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    zs = robust_zscore(vals)
    assert all(z is not None for z in zs)
    # Middle value should have z ≈ 0
    assert abs(zs[2]) < 0.1  # type: ignore[arg-type]


def test_robust_zscore_clips_to_3() -> None:
    vals = [0.0] * 10 + [1_000_000.0]
    zs = robust_zscore(vals)
    assert all(z is not None for z in zs)
    # Extreme outlier must be clipped at 3
    assert zs[-1] == pytest.approx(3.0)  # type: ignore[arg-type]


def test_robust_zscore_with_nones() -> None:
    vals: list[float | None] = [1.0, None, 3.0, 4.0, 5.0, None, 7.0, 8.0]
    zs = robust_zscore(vals)
    assert zs[1] is None and zs[5] is None  # None positions preserved
    assert all(z is not None for i, z in enumerate(zs) if i not in {1, 5})


def test_robust_zscore_too_few_values() -> None:
    # Fewer than 4 non-null values → all None
    zs = robust_zscore([1.0, None, 3.0, None])
    assert all(z is None for z in zs)


def test_percentile_rank_ascending() -> None:
    vals = [10.0, 20.0, 30.0, 40.0]
    pcts = percentile_rank(vals)
    # With 4 values: 0, 1/3, 2/3, 1
    assert pcts[0] == pytest.approx(0.0)
    assert pcts[-1] == pytest.approx(1.0)
    assert pcts[1] is not None and pcts[2] is not None
    assert pcts[1] < pcts[2]  # type: ignore[operator]


def test_percentile_rank_all_none() -> None:
    pcts = percentile_rank([None, None, None])
    assert all(p is None for p in pcts)


# ---------------------------------------------------------------------------
# Momentum computation
# ---------------------------------------------------------------------------

def _make_prices(n_days: int, start: float = 100.0, pct_per_day: float = 0.001) -> dict[str, float]:
    """Create a price series with given length from a fixed date."""
    base = date(2026, 1, 2)
    out: dict[str, float] = {}
    price = start
    day = base
    added = 0
    while added < n_days:
        # Skip weekends
        if day.weekday() < 5:
            out[day.isoformat()] = price
            price *= (1 + pct_per_day)
            added += 1
        day = date.fromordinal(day.toordinal() + 1)
    return out


def test_momentum_12_1_positive_trend() -> None:
    prices = _make_prices(260)
    trade_dates = [date.fromisoformat(d) for d in sorted(prices.keys())]
    sec_issuer = {"SEC1": "ISS1"}
    price_map = {"SEC1": prices}
    result = _momentum_rows(price_map, sec_issuer, trade_dates)
    assert "ISS1" in result
    # Upward trend → 12-1 momentum should be positive
    m12 = result["ISS1"]["momentum_12_1"]
    assert m12 is not None and m12 > 0


def test_momentum_hi52w_near_1_at_peak() -> None:
    prices = _make_prices(260)
    trade_dates = [date.fromisoformat(d) for d in sorted(prices.keys())]
    sec_issuer = {"SEC1": "ISS1"}
    result = _momentum_rows({"SEC1": prices}, sec_issuer, trade_dates)
    hi52 = result["ISS1"]["momentum_hi52w"]
    # Monotonically increasing series → current price IS the 52W high → ratio ≈ 1
    assert hi52 is not None and hi52 == pytest.approx(1.0, abs=0.001)


def test_momentum_missing_history() -> None:
    # Only 10 days of data — not enough for 12-1 or 6-1
    prices = _make_prices(10)
    trade_dates = [date.fromisoformat(d) for d in sorted(prices.keys())]
    result = _momentum_rows({"SEC1": prices}, {"SEC1": "ISS1"}, trade_dates)
    if "ISS1" in result:
        assert result["ISS1"].get("momentum_12_1") is None


def test_nth_trading_date() -> None:
    dates = [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)]
    assert _nth_trading_date(dates, 0) == date(2026, 1, 7)  # most recent
    assert _nth_trading_date(dates, 1) == date(2026, 1, 6)
    assert _nth_trading_date(dates, 10) is None  # not enough dates


# ---------------------------------------------------------------------------
# Factor engine integration (empty database)
# ---------------------------------------------------------------------------

def test_compute_factors_empty_db(duck) -> None:
    """With no price data, compute_factors returns 0 and writes nothing."""
    n = compute_factors(duck)
    assert n == 0
    with duck.cursor() as cur:
        count = cur.execute("SELECT COUNT(*) FROM factor_score").fetchone()[0]
    assert count == 0


def test_latest_scores_no_data(duck) -> None:
    as_of, scores = latest_scores(duck, "NONEXISTENT")
    assert as_of is None
    assert scores == []


# ---------------------------------------------------------------------------
# Registry entries
# ---------------------------------------------------------------------------

def test_composite_sub_metrics_registered() -> None:
    from cerno.quant.registry import METRICS
    for factor_id, subs in _COMPOSITE_SUBS.items():
        assert factor_id in METRICS, f"Composite {factor_id} not in registry"
        for sub_id in subs:
            assert sub_id in METRICS, f"Sub-metric {sub_id} not in registry"


def test_negate_set_subset_of_known_metrics() -> None:
    from cerno.quant.registry import METRICS
    for mid in _NEGATE:
        assert mid in METRICS, f"Negated metric {mid} not in registry"


# ---------------------------------------------------------------------------
# API endpoint (empty database)
# ---------------------------------------------------------------------------

def test_factors_endpoint_missing_symbol(client) -> None:
    r = client.get("/api/v1/factors/ZZZNOTREAL")
    assert r.status_code == 200
    body = r.json()
    # Should return an empty page, not 404
    assert body["data"]["factors"] == [] or body["data"]["as_of"] is None


def test_factors_endpoint_no_data(client) -> None:
    # Seed a minimal issuer + security
    storage: Storage = client.app.state.storage
    with storage.duck.cursor() as cur:
        cur.execute(
            "INSERT INTO issuer (id, name) VALUES ('I_AAPL', 'Apple Inc.')"
        )
        cur.execute(
            "INSERT INTO security (id, issuer_id, ticker, exchange, active) "
            "VALUES ('S_AAPL', 'I_AAPL', 'AAPL', 'NASDAQ', TRUE)"
        )
    r = client.get("/api/v1/factors/AAPL")
    assert r.status_code == 200
    body = r.json()
    # Data structure must be valid even with no computed scores
    data = body["data"]
    assert "factors" in data
    assert isinstance(data["factors"], list)
    # All composites must be present
    factor_ids = {f["id"] for f in data["factors"]}
    assert factor_ids == set(_COMPOSITE_SUBS)
