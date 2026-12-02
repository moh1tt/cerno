# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screener unit tests (P2-05, SC-1..SC-6)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.quant.screener import (
    FIELDS,
    PRESETS,
    FilterChip,
    chips_to_query,
    chips_to_sql,
    parse_query,
    refresh_screen_table,
    run_screen,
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


def _seed_stock(duck: DuckDB, ticker: str, sector: str = "technology", n_bars: int = 300) -> None:
    """Seed a minimal issuer + security + bars + factor scores."""
    issuer_id = f"I_{ticker}"
    sec_id = f"S_{ticker}"
    with duck.cursor() as cur:
        cur.execute(
            "INSERT OR IGNORE INTO issuer (id, name, sector, industry) VALUES (?, ?, ?, ?)",
            [issuer_id, f"{ticker} Corp", sector, "software"],
        )
        cur.execute(
            "INSERT OR IGNORE INTO security "
            "(id, issuer_id, ticker, exchange, type, active)"
            " VALUES (?, ?, ?, 'NASDAQ', 'stock', TRUE)",
            [sec_id, issuer_id, ticker],
        )
        for i in range(n_bars):
            d = dt.date(2025, 1, 2) + dt.timedelta(days=i)
            p = 100.0 + i * 0.5
            cur.execute(
                "INSERT OR IGNORE INTO bar_1d "
                "(security_id, date, o, h, l, c, v, provider) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [sec_id, d, p, p + 1, p - 1, p, 1_000_000, "demo"],
            )
        # Seed a cerno_score factor score
        today = dt.date(2025, 1, 2) + dt.timedelta(days=n_bars - 1)
        cur.execute(
            "INSERT OR IGNORE INTO factor_score "
            "(issuer_id, date, factor, raw, z, pct_universe, pct_industry)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [issuer_id, today, "cerno_score", 75.0, 1.0, 75.0, 75.0],
        )
        cur.execute(
            "INSERT OR IGNORE INTO factor_score "
            "(issuer_id, date, factor, raw, z, pct_universe, pct_industry)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            [issuer_id, today, "quality", 0.8, 1.2, 80.0, 80.0],
        )


# ---------------------------------------------------------------------------
# Field catalog (SC-1)
# ---------------------------------------------------------------------------


def test_fields_catalog_non_empty() -> None:
    assert len(FIELDS) > 30


def test_fields_all_have_category() -> None:
    for f in FIELDS.values():
        assert f.category, f"{f.id} missing category"


def test_fields_all_have_label() -> None:
    for f in FIELDS.values():
        assert f.label, f"{f.id} missing label"


def test_fields_includes_core_fields() -> None:
    for key in ("cerno_score", "quality_pct", "pe_ttm", "pct_chg_1d", "rsi_14", "mkt_cap"):
        assert key in FIELDS, f"Missing field: {key}"


# ---------------------------------------------------------------------------
# Filter DSL (SC-2)
# ---------------------------------------------------------------------------


def test_parse_simple_expression() -> None:
    chips = parse_query("quality_pct > 70")
    assert len(chips) == 1
    assert chips[0].field == "quality_pct"
    assert chips[0].op == ">"
    assert chips[0].value == 70.0


def test_parse_and_chain() -> None:
    chips = parse_query("quality_pct > 70 AND pe_ttm < 25")
    assert len(chips) == 2
    assert chips[0].field == "quality_pct"
    assert chips[1].field == "pe_ttm"


def test_parse_or_treated_as_and() -> None:
    chips = parse_query("cerno_score > 60 OR rsi_14 < 35")
    assert len(chips) == 2


def test_parse_empty_string() -> None:
    assert parse_query("") == []


def test_parse_invalid_field_skipped() -> None:
    chips = parse_query("nonexistent_field > 100 AND cerno_score > 50")
    assert len(chips) == 1
    assert chips[0].field == "cerno_score"


def test_parse_all_operators() -> None:
    for op in ("=", "!=", "<", ">", "<=", ">="):
        chips = parse_query(f"cerno_score {op} 50")
        assert len(chips) == 1
        assert chips[0].op == op


def test_chips_to_query_round_trip() -> None:
    query = "quality_pct > 70 AND pe_ttm < 25"
    chips = parse_query(query)
    result = chips_to_query(chips)
    # Must round-trip back to the same chips
    chips2 = parse_query(result)
    assert len(chips) == len(chips2)
    for a, b in zip(chips, chips2, strict=False):
        assert a.field == b.field
        assert a.op == b.op
        assert abs(a.value - b.value) < 1e-9


def test_chips_to_sql_empty() -> None:
    clause, params = chips_to_sql([])
    assert clause == ""
    assert params == []


def test_chips_to_sql_single() -> None:
    chip = FilterChip(field="cerno_score", op=">", value=60.0)
    clause, params = chips_to_sql([chip])
    assert "cerno_score" in clause
    assert ">" in clause
    assert params == [60.0]


def test_chips_to_sql_multiple() -> None:
    chips = [
        FilterChip("cerno_score", ">", 60.0),
        FilterChip("pe_ttm", "<", 20.0),
    ]
    clause, params = chips_to_sql(chips)
    assert "AND" in clause
    assert len(params) == 2


# ---------------------------------------------------------------------------
# Refresh screen table (SC-6)
# ---------------------------------------------------------------------------


def test_refresh_empty_db(duck: DuckDB) -> None:
    n = refresh_screen_table(duck)
    assert n == 0


def test_refresh_with_stock(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")
    n = refresh_screen_table(duck)
    assert n == 1


def test_refresh_multiple_stocks(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")
    _seed_stock(duck, "MSFT", sector="technology")
    _seed_stock(duck, "JNJ", sector="healthcare")
    n = refresh_screen_table(duck)
    assert n == 3


def test_refresh_cerno_score_populated(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")
    refresh_screen_table(duck)
    with duck.cursor() as cur:
        row = cur.execute("SELECT cerno_score FROM screen_row WHERE ticker = 'AAPL'").fetchone()
    assert row is not None
    assert row[0] == 75.0


# ---------------------------------------------------------------------------
# Run screen (SC-2 / SC-3 / SC-4)
# ---------------------------------------------------------------------------


def test_run_screen_no_filter(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")
    _seed_stock(duck, "MSFT")
    refresh_screen_table(duck)
    rows, total = run_screen(duck, [], sort_by="ticker", sort_desc=False)
    assert total == 2
    assert len(rows) == 2


def test_run_screen_filter_matches(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")  # cerno_score = 75
    _seed_stock(duck, "MSFT")  # cerno_score = 75
    refresh_screen_table(duck)
    chips = parse_query("cerno_score > 70")
    _rows, total = run_screen(duck, chips)
    assert total == 2


def test_run_screen_filter_excludes(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")  # cerno_score = 75
    refresh_screen_table(duck)
    chips = parse_query("cerno_score > 90")
    _rows, total = run_screen(duck, chips)
    assert total == 0


def test_run_screen_sort_desc(duck: DuckDB) -> None:
    _seed_stock(duck, "AAPL")
    refresh_screen_table(duck)
    rows, _ = run_screen(duck, [], sort_by="cerno_score", sort_desc=True)
    assert len(rows) == 1
    assert rows[0].ticker == "AAPL"


def test_run_screen_limit(duck: DuckDB) -> None:
    for ticker in ("AAPL", "MSFT", "GOOG", "AMZN"):
        _seed_stock(duck, ticker)
    refresh_screen_table(duck)
    rows, total = run_screen(duck, [], limit=2)
    assert len(rows) == 2
    assert total == 4


def test_run_screen_offset(duck: DuckDB) -> None:
    for ticker in ("AAPL", "MSFT"):
        _seed_stock(duck, ticker)
    refresh_screen_table(duck)
    rows, total = run_screen(duck, [], sort_by="ticker", sort_desc=False, limit=1, offset=1)
    assert total == 2
    assert len(rows) == 1
    assert rows[0].ticker == "MSFT"


# ---------------------------------------------------------------------------
# Presets (SC-5)
# ---------------------------------------------------------------------------


def test_presets_non_empty() -> None:
    assert len(PRESETS) >= 5


def test_presets_all_parseable() -> None:
    for preset in PRESETS:
        chips = parse_query(preset.query)
        assert len(chips) > 0, f"Preset {preset.id!r} has no parseable chips"


def test_presets_round_trip() -> None:
    for preset in PRESETS:
        chips = parse_query(preset.query)
        text = chips_to_query(chips)
        chips2 = parse_query(text)
        assert len(chips) == len(chips2)


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------


def test_api_fields(client: TestClient) -> None:
    resp = client.get("/api/v1/screener/fields")
    assert resp.status_code == 200
    data = resp.json()
    assert "data" in data
    assert "fields" in data["data"]
    assert len(data["data"]["fields"]) > 30


def test_api_presets(client: TestClient) -> None:
    resp = client.get("/api/v1/screener/presets")
    assert resp.status_code == 200
    data = resp.json()
    assert "data" in data
    assert len(data["data"]["presets"]) >= 5


def test_api_run_empty_db(client: TestClient) -> None:
    resp = client.post("/api/v1/screener/run", json={"query": ""})
    assert resp.status_code == 200
    data = resp.json()
    assert data["data"]["total"] == 0
    assert data["data"]["rows"] == []


def test_api_run_with_query(client: TestClient) -> None:
    resp = client.post("/api/v1/screener/run", json={"query": "cerno_score > 50"})
    assert resp.status_code == 200
    data = resp.json()
    assert "total" in data["data"]
    assert "coverage" in data["data"]


def test_api_run_with_chips(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/screener/run",
        json={"chips": [{"field": "cerno_score", "op": ">", "value": 50}]},
    )
    assert resp.status_code == 200


def test_api_run_invalid_field_in_chips_ignored(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/screener/run",
        json={"chips": [{"field": "INJECTION; DROP TABLE", "op": ">", "value": 50}]},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["data"]["total"] == 0
