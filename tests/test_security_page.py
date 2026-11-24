# SPDX-License-Identifier: AGPL-3.0-or-later
"""One security on demand: listing lookup, profile, key stats (P1-06)."""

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
from cerno.plugin_sdk.schemas import Bar, SecurityRef
from cerno.securities.resolve import Found, add_listing, lookup
from cerno.securities.stats import key_stats
from cerno.storage import Storage, open_storage

ISSUER, SEC = "iss_t", "sec_t"
NOW = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    with opened.duck.cursor() as cur:
        cur.execute("INSERT INTO issuer (id, name) VALUES (?, 'Test Co')", [ISSUER])
        cur.execute(
            "INSERT INTO security (id, issuer_id, ticker, active) VALUES (?, ?, 'BRK-B', true)",
            [SEC, ISSUER],
        )
    yield opened
    opened.close()


def _bars(storage: Storage, days: int = 300, close: float = 100.0) -> None:
    start = NOW.date() - timedelta(days=days)
    bars = [
        Bar(ts=datetime.combine(start + timedelta(days=i), datetime.min.time(), UTC),
            open=close, high=close + 1, low=close - 1, close=close, volume=1000.0)
        for i in range(days + 1)
        if (start + timedelta(days=i)).weekday() < 5
    ]  # fmt: skip
    write_daily(storage.duck, SEC, "px", bars, NOW)


def _eps(storage: Storage, filed: datetime, value: float) -> None:
    """Four quarters of diluted EPS, all filed at `filed`."""
    ends = [date(2025, 12, 27), date(2026, 3, 28), date(2026, 6, 27), date(2026, 9, 26)]
    starts = [date(2025, 9, 28), date(2025, 12, 28), date(2026, 3, 29), date(2026, 6, 28)]
    with storage.duck.cursor() as cur:
        for start, end in zip(starts, ends, strict=True):
            cur.execute(
                "INSERT INTO fundamental_fact (issuer_id, concept, period_type, period_start, "
                "period_end, value, unit, filed_at, accession, provider, form) "
                "VALUES (?, 'eps_diluted', 'quarterly', ?, ?, ?, 'USD/shares', ?, 'A1', "
                "'sec_edgar', '10-Q')",
                [ISSUER, start, end, value, filed],
            )


def test_lookup_normalizes_share_classes(storage: Storage) -> None:
    assert lookup(storage.duck, "brk.b") == Found(SEC, "BRK-B", ISSUER)
    assert lookup(storage.duck, "BRK/B") is not None
    assert lookup(storage.duck, "ZZZZ") is None


def test_adding_one_listing_leaves_the_others_alone(storage: Storage) -> None:
    add_listing(storage.duck, SecurityRef(symbol="new.a", name="New Co", cik="123"), NOW.date())
    with storage.duck.cursor() as cur:
        rows = cur.execute("SELECT ticker, active FROM security ORDER BY ticker").fetchall()
    assert rows == [("BRK-B", True), ("NEW-A", True)]
    add_listing(storage.duck, SecurityRef(symbol="NEW-A", name="New Co", cik="123"), NOW.date())
    with storage.duck.cursor() as cur:
        assert cur.execute("SELECT count(*) FROM security").fetchone() == (2,)


def test_key_stats_from_stored_data(storage: Storage) -> None:
    _bars(storage)
    _eps(storage, datetime(2026, 10, 30, tzinfo=UTC), 1.25)
    stats = key_stats(storage.duck, Found(SEC, "BRK-B", ISSUER), NOW)
    assert stats.price == 100.0 and stats.as_of is not None
    values = stats.values
    assert values["pe_ttm"] == pytest.approx(20.0)  # 100 / (4 × 1.25)
    assert (values["low_52w"], values["high_52w"]) == (99.0, 101.0)
    assert values["adv_3m"] == 1000.0
    assert values["dividend_yield_ttm"] == 0.0
    assert values["market_cap"] is None  # no shares count stored
    assert values["beta_2y"] is None  # no SPY stored


@settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(filed_days_after=st.integers(min_value=-30, max_value=30))
def test_key_stats_are_point_in_time(storage: Storage, filed_days_after: int) -> None:
    """A filing counts only once it is public at `as_of` (CLAUDE.md rule 5)."""
    with storage.duck.cursor() as cur:
        cur.execute("DELETE FROM fundamental_fact")
        cur.execute("DELETE FROM bar_1d")
    _bars(storage)
    filed = NOW + timedelta(days=filed_days_after)
    _eps(storage, filed, 2.5)
    pe = key_stats(storage.duck, Found(SEC, "BRK-B", ISSUER), NOW).values["pe_ttm"]
    if filed <= NOW:
        assert pe == pytest.approx(10.0)
    else:
        assert pe is None


def test_security_endpoint_on_demo(client: TestClient) -> None:
    # Nothing is stored yet: the ticker is looked up, added, priced and profiled on open.
    body = client.get("/api/v1/securities/aapl").json()
    data = body["data"]
    assert data["symbol"] == "AAPL" and data["name"] == "Apple Inc."
    assert data["sector"] and data["industry"] and data["active"]
    stats = {s["id"]: s["value"] for s in data["key_stats"]["stats"]}
    assert stats["market_cap"] > 1e11 and stats["pe_ttm"] > 0 and stats["adv_3m"] > 0
    assert stats["low_52w"] <= data["key_stats"]["price"] <= stats["high_52w"]
    # The benchmark (SPY) is stored on first use, so beta is there on the first open.
    assert stats["beta_2y"] is not None and 0 < stats["beta_2y"] < 3
    assert body["meta"]["missing_capabilities"] == []

    spy = client.get("/api/v1/securities/SPY").json()["data"]
    assert spy["type"] == "etf" and spy["key_stats"]["price"] > 0

    assert client.get("/api/v1/securities/ZZZZQ").status_code == 404
    # Other endpoints open unstored tickers the same way.
    assert client.get("/api/v1/bars/MSFT").status_code == 200
    assert client.get("/api/v1/fundamentals/NVDA").status_code == 200


def test_metrics_endpoint(client: TestClient) -> None:
    metrics = {m["id"]: m for m in client.get("/api/v1/metrics").json()["data"]}
    assert metrics["pe_ttm"]["unit"] == "ratio"
    assert "four quarters" in metrics["pe_ttm"]["formula"]
