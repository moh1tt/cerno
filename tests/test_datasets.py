# SPDX-License-Identifier: AGPL-3.0-or-later
"""Data Health: dataset stats, freshness, sanity checks, demo status and Sync now."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from cerno.jobs.tracker import JobDefinition, JobHandle, JobTracker
from cerno.storage.datasets import BY_ID, DATASETS, inspect
from cerno.storage.duck import DuckDB

NOW = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)


def duck_of(client: TestClient) -> DuckDB:
    duck: DuckDB = client.app.state.storage.duck  # type: ignore[attr-defined]
    return duck


def bars(duck: DuckDB, rows: list[tuple[str, date, float, float, float, str]]) -> None:
    with duck.cursor() as cur:
        cur.executemany(
            "INSERT INTO bar_1d (security_id, date, o, h, l, c, v, provider) "
            "VALUES (?, ?, 1, ?, ?, ?, 100, ?)",
            rows,
        )


def by_id(client: TestClient) -> dict[str, dict[str, Any]]:
    r = client.get("/api/v1/datasets")
    assert r.status_code == 200
    return {d["id"]: d for d in r.json()["data"]}


def test_every_table_in_the_registry_exists(client: TestClient) -> None:
    duck = duck_of(client)
    for spec in DATASETS:
        stats = inspect(duck, spec, NOW)
        assert stats.rows == 0 and stats.status == "empty"
        assert [c.failed for c in stats.checks] == [0] * len(spec.checks)


def test_prices_freshness_providers_and_bad_bars(client: TestClient) -> None:
    duck = duck_of(client)
    today = NOW.date()
    bars(duck, [("S1", today - timedelta(days=1), 10, 9, 9.5, "tiingo"),
                ("S2", today - timedelta(days=1), 10, 9, 9.5, "tiingo"),
                ("S3", today - timedelta(days=2), 10, 9, 9.5, "polygon")])  # fmt: skip
    stats = inspect(duck, BY_ID["prices"], NOW)
    assert stats.rows == 3 and stats.status == "ok"
    assert stats.latest == datetime(2026, 11, 22, tzinfo=UTC)
    assert stats.providers == {"tiingo": 2, "polygon": 1}

    assert inspect(duck, BY_ID["prices"], NOW + timedelta(days=10)).status == "stale"

    bars(duck, [("S4", today, 8, 9, 8.5, "fmp"), ("S5", today, 10, 9, 0, "fmp")])  # h<l, c<=0
    stats = inspect(duck, BY_ID["prices"], NOW)
    assert stats.status == "failing"
    assert [(c.id, c.failed) for c in stats.checks] == [("bar_shape", 2)]


def test_fundamentals_filed_before_period_end_fails(client: TestClient) -> None:
    duck = duck_of(client)
    with duck.cursor() as cur:
        cur.execute(
            "INSERT INTO fundamental_fact "
            "(issuer_id, concept, period_type, period_end, value, filed_at, provider) VALUES "
            "('I1', 'Revenues', 'Q', DATE '2026-06-30', 1, TIMESTAMPTZ '2026-08-01', 'sec_edgar'),"
            "('I1', 'Revenues', 'Q', DATE '2026-09-30', 1, TIMESTAMPTZ '2026-09-01', 'sec_edgar')"
        )
    stats = inspect(duck, BY_ID["fundamentals"], NOW)
    assert [(c.id, c.failed) for c in stats.checks] == [("filed_early", 1)]


def test_graph_edges_need_evidence(client: TestClient) -> None:
    duck = duck_of(client)
    with duck.cursor() as cur:
        cur.execute("INSERT INTO relationship (id, src_id, dst_id, type) VALUES "
                    "('r1', 'A', 'B', 'supplier'), ('r2', 'A', 'C', 'supplier')")  # fmt: skip
        cur.execute("INSERT INTO relationship_evidence (relationship_id, url) VALUES "
                    "('r1', 'https://www.sec.gov/x')")  # fmt: skip
    stats = inspect(duck, BY_ID["graph"], NOW)
    assert stats.status == "failing" and stats.checks[0].failed == 1


def test_api_reports_demo_for_empty_datasets_in_demo_mode(client: TestClient) -> None:
    data = by_id(client)
    assert list(data) == [d.id for d in DATASETS]
    assert all(d["status"] == "demo" and d["rows"] == 0 for d in data.values())
    assert data["prices"]["max_age_hours"] == 96
    assert data["graph"]["max_age_hours"] is None
    assert [k for k, d in data.items() if d["sync_available"]] == [
        "universe",
        "classification",
        "prices",
        "intraday",
        "fundamentals",
        "institutions",
    ]

    bars(duck_of(client), [("S1", datetime.now(UTC).date(), 10, 9, 9.5, "demo")])
    prices = by_id(client)["prices"]
    assert prices["status"] == "ok" and prices["providers"] == [{"provider": "demo", "rows": 1}]


def test_sync_now(client: TestClient) -> None:
    assert client.post("/api/v1/datasets/nope/sync", json={}).status_code == 404
    r = client.post("/api/v1/datasets/news/sync", json={})
    assert r.status_code == 409 and "can't be synced" in r.json()["detail"]
    assert client.post("/api/v1/datasets/news/sync", content="x").status_code == 415

    async def news(handle: JobHandle) -> str:
        return "ok"

    tracker: JobTracker = client.app.state.jobs  # type: ignore[attr-defined]
    tracker.register(JobDefinition("sync_news", "News", "news", news))
    job = client.post("/api/v1/datasets/news/sync", json={}).json()
    assert job["kind"] == "sync_news" and job["dataset"] == "news"
    data = by_id(client)["news"]
    assert data["sync_available"] is True and data["job"]["id"] == job["id"]
