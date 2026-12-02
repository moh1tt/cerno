# SPDX-License-Identifier: AGPL-3.0-or-later
"""Market analytics unit tests (P2-04, SM-1..SM-30)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.quant.market import (
    _ema,
    _zscore_list,
    compute_breadth,
    compute_factor_returns,
    heatmap_tiles,
    latest_breadth,
    latest_factor_returns,
    rrg_data,
    sector_perf_matrix,
    top_movers,
)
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


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        yield tc


def _seed_security(duck: DuckDB, ticker: str = "AAPL", sector: str = "tech") -> None:
    """Insert a minimal issuer + security + bar history for testing."""
    with duck.cursor() as cur:
        cur.execute(
            "INSERT INTO issuer (id, name, sector, industry) VALUES (?, ?, ?, ?)",
            [f"I_{ticker}", f"{ticker} Corp", sector, f"{sector}_software"],
        )
        cur.execute(
            "INSERT INTO security (id, issuer_id, ticker, exchange, active) "
            "VALUES (?, ?, ?, 'NYSE', TRUE)",
            [f"S_{ticker}", f"I_{ticker}", ticker],
        )
        # 300 days of synthetic prices: monotonically increasing so we can test returns
        base = date(2025, 1, 2)
        for i in range(300):
            (
                base.replace(day=1)
                if False
                else date(2025 + i // 365, 1 + (i % 365) // 30, max(1, (i % 30) + 1))
            )
            try:
                price = 100.0 + i * 0.1
                cur.execute(
                    "INSERT OR IGNORE INTO bar_1d (security_id, date, o, h, l, c, v, provider) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'demo')",
                    [
                        f"S_{ticker}",
                        date(2025, 1, 1) + __import__("datetime").timedelta(days=i),
                        price,
                        price * 1.01,
                        price * 0.99,
                        price,
                        1_000_000,
                        "demo",
                    ],
                )
            except Exception:
                pass


def _seed_simple_bars(
    duck: DuckDB, ticker: str = "TEST", n: int = 60, sector: str = "technology"
) -> None:
    """Insert a minimal issuer/security with n daily bars."""
    with duck.cursor() as cur:
        cur.execute(
            "INSERT OR IGNORE INTO issuer (id, name, sector, industry) VALUES (?, ?, ?, ?)",
            [f"I_{ticker}", f"{ticker} Inc", sector, "software"],
        )
        cur.execute(
            "INSERT OR IGNORE INTO security (id, issuer_id, ticker, exchange, active) "
            "VALUES (?, ?, ?, 'NASDAQ', TRUE)",
            [f"S_{ticker}", f"I_{ticker}", ticker],
        )
        import datetime as dt

        for i in range(n):
            d = dt.date(2025, 1, 2) + dt.timedelta(days=i)
            p = 100.0 + i * 0.5
            cur.execute(
                "INSERT OR IGNORE INTO bar_1d "
                "(security_id, date, o, h, l, c, v, provider) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [f"S_{ticker}", d, p, p + 1, p - 1, p, 500_000, "demo"],
            )


# ---------------------------------------------------------------------------
# _ema
# ---------------------------------------------------------------------------


def test_ema_flat_series() -> None:
    vals = [5.0, 5.0, 5.0, 5.0]
    result = _ema(vals, 2)
    assert all(abs(v - 5.0) < 1e-9 for v in result)


def test_ema_converges() -> None:
    # EMA of a step function should converge toward the new level
    vals = [0.0] * 10 + [100.0] * 10
    result = _ema(vals, 4)
    assert result[-1] > 80.0
    assert result[0] == 0.0


def test_ema_empty() -> None:
    assert _ema([], 5) == []


# ---------------------------------------------------------------------------
# _zscore_list
# ---------------------------------------------------------------------------


def test_zscore_list_centers_at_100() -> None:
    vals = [1.0, 2.0, 3.0, 4.0, 5.0]
    zs = _zscore_list(vals)
    assert abs(sum(zs) / len(zs) - 100.0) < 1e-9


def test_zscore_list_all_equal() -> None:
    assert _zscore_list([3.0] * 5) == [100.0] * 5


def test_zscore_list_single() -> None:
    assert _zscore_list([42.0]) == [100.0]


# ---------------------------------------------------------------------------
# heatmap_tiles — empty DB
# ---------------------------------------------------------------------------


def test_heatmap_tiles_empty_db(duck: DuckDB) -> None:
    tiles = heatmap_tiles(duck, "1d")
    assert tiles == []


def test_heatmap_tiles_with_data(duck: DuckDB) -> None:
    _seed_simple_bars(duck, "AAPL", sector="technology")
    tiles = heatmap_tiles(duck, "1d")
    assert len(tiles) == 1
    t = tiles[0]
    assert t.ticker == "AAPL"
    assert t.sector == "technology"
    assert t.pct_chg is not None


# ---------------------------------------------------------------------------
# top_movers — empty DB
# ---------------------------------------------------------------------------


def test_top_movers_empty_db(duck: DuckDB) -> None:
    movers = top_movers(duck, "gainers", 10)
    assert movers == []


def test_top_movers_with_data(duck: DuckDB) -> None:
    _seed_simple_bars(duck, "UP1")
    _seed_simple_bars(duck, "UP2")
    movers = top_movers(duck, "gainers", 10)
    assert len(movers) >= 1
    # All movers should have pct_chg > 0 (monotone increasing prices)
    assert all(m.pct_chg is not None and m.pct_chg > 0 for m in movers)


def test_top_movers_losers(duck: DuckDB) -> None:
    _seed_simple_bars(duck, "DN1")
    movers = top_movers(duck, "losers", 10)
    # With positive-trend bars, losers list should be empty or smallest gainer
    assert isinstance(movers, list)


# ---------------------------------------------------------------------------
# sector_perf_matrix — empty DB
# ---------------------------------------------------------------------------


def test_sector_perf_matrix_empty_db(duck: DuckDB) -> None:
    rows = sector_perf_matrix(duck)
    assert rows == []


def test_sector_perf_matrix_with_data(duck: DuckDB) -> None:
    _seed_simple_bars(duck, "ABC", sector="technology")
    rows = sector_perf_matrix(duck)
    assert len(rows) >= 1
    r = next(r for r in rows if r.sector_id == "technology")
    assert r.ret_1d is not None


# ---------------------------------------------------------------------------
# rrg_data — empty DB
# ---------------------------------------------------------------------------


def test_rrg_data_empty_db(duck: DuckDB) -> None:
    result = rrg_data(duck)
    assert result == []


# ---------------------------------------------------------------------------
# compute_breadth
# ---------------------------------------------------------------------------


def test_compute_breadth_empty_db(duck: DuckDB) -> None:
    compute_breadth(duck)  # should not raise
    result = latest_breadth(duck)
    assert result.as_of is None


def test_compute_breadth_stores_snapshot(duck: DuckDB) -> None:
    _seed_simple_bars(duck, "X1", n=210)
    _seed_simple_bars(duck, "X2", n=210)
    compute_breadth(duck)
    result = latest_breadth(duck)
    assert result.as_of is not None
    assert result.pct_above_50 is not None
    assert 0.0 <= result.pct_above_50 <= 1.0
    assert result.pct_above_200 is not None
    assert result.advances is not None and result.declines is not None


# ---------------------------------------------------------------------------
# compute_factor_returns
# ---------------------------------------------------------------------------


def test_compute_factor_returns_empty_db(duck: DuckDB) -> None:
    compute_factor_returns(duck)  # should not raise
    result = latest_factor_returns(duck)
    assert result == []


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------


def test_markets_heatmap_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/markets/heatmap")
    assert resp.status_code == 200
    body = resp.json()
    assert "data" in body
    assert "tiles" in body["data"]
    assert isinstance(body["data"]["tiles"], list)


def test_markets_movers_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/markets/movers?kind=gainers")
    assert resp.status_code == 200
    assert resp.json()["data"]["kind"] == "gainers"


def test_markets_breadth_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/markets/breadth")
    assert resp.status_code == 200
    assert "pct_above_50" in resp.json()["data"]


def test_sectors_performance_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/sectors/performance")
    assert resp.status_code == 200
    assert isinstance(resp.json()["data"], list)


def test_sectors_rrg_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/sectors/rrg")
    assert resp.status_code == 200
    assert "sectors" in resp.json()["data"]


def test_factor_monitor_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/markets/factor-monitor")
    assert resp.status_code == 200
    assert "series" in resp.json()["data"]


def test_macro_series_endpoint_missing_key(client: TestClient) -> None:
    resp = client.get("/api/v1/macro/series/DGS10")
    assert resp.status_code == 200
    body = resp.json()
    # Without FRED key, returns empty observations with missing_capabilities
    assert body["data"]["series_id"] == "DGS10"
    assert isinstance(body["data"]["observations"], list)


def test_macro_dashboard_endpoint_missing_key(client: TestClient) -> None:
    resp = client.get("/api/v1/macro/dashboard")
    assert resp.status_code == 200
    body = resp.json()
    assert "series" in body["data"]
