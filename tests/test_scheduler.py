# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scheduler: schedules, overrides, persisted run history, interrupted runs and retries."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.jobs.scheduler import ET, INTERRUPTED, RUNS_KEPT, JobScheduler, RunLog, parse_cron
from cerno.jobs.tracker import JobDefinition, JobHandle, JobState, JobTracker
from cerno.storage import Storage, open_storage
from cerno.storage.models import Job, JobRun


def wait_finished(client: TestClient, job_id: str) -> dict[str, object]:
    for _ in range(200):
        job = next(j for j in client.get("/api/v1/jobs").json()["data"] if j["id"] == job_id)
        if job["finished_at"]:
            return job  # type: ignore[no-any-return]
        client.portal.call(asyncio.sleep, 0.02)  # type: ignore[attr-defined]
    raise AssertionError("job did not finish")


def test_parse_cron() -> None:
    assert parse_cron("0 6 * * 1-5").timezone == ET
    with pytest.raises(ValueError, match="five fields"):
        parse_cron("0 6 * *")
    with pytest.raises(ValueError, match="Not a valid schedule"):
        parse_cron("61 6 * * *")


def test_schedules_api(client: TestClient) -> None:
    schedules = {s["kind"]: s for s in client.get("/api/v1/jobs/schedules").json()["data"]}
    assert list(schedules) == [
        "sync_universe",
        "classify_issuers",
        "identify_securities",
        "sync_fundamentals",
        "sync_bars_daily",
        "sync_bars_intraday",
        "watch_filings",
        "sync_13f",
        "sync_news",
        "enrich_docs",
        "compute_factors",
        "compute_breadth",
        "compute_factor_returns",
        "refresh_screener",
        "evaluate_alerts",
        "ingest_graph",
        "compute_graph_exposure",
    ]
    assert schedules["sync_13f"]["enabled"] is False  # opt-in: ~100 MB download per quarter
    assert schedules["sync_13f"]["next_run_at"] is None
    assert "100 MB" in schedules["sync_13f"]["note"]
    assert schedules["sync_universe"]["note"] is None
    assert schedules["classify_issuers"]["cron"] == "30 6 * * *"
    assert schedules["identify_securities"]["cron"] == "45 6 * * *"
    assert schedules["sync_fundamentals"]["cron"] == "0 7 * * *"
    assert schedules["watch_filings"]["cron"] == "*/10 * * * *"
    assert schedules["sync_bars_daily"]["cron"] == "30 17 * * 1-5"
    assert schedules["sync_bars_intraday"]["cron"] == "20 16 * * 1-5"
    universe = schedules["sync_universe"]
    assert universe["cron"] == "0 6 * * *"
    assert universe["default_cron"] == "0 6 * * *" and universe["enabled"] is True
    nxt = datetime.fromisoformat(universe["next_run_at"]).astimezone(ET)
    assert (nxt.hour, nxt.minute) == (6, 0) and universe["last_run"] is None

    url = "/api/v1/jobs/schedules/sync_universe"
    changed = client.put(url, json={"cron": "30  7 * * 1-5"}).json()
    assert changed["cron"] == "30 7 * * 1-5"
    nxt = datetime.fromisoformat(changed["next_run_at"]).astimezone(ET)
    assert (nxt.hour, nxt.minute) == (7, 30) and nxt > datetime.now(ET)

    bad = client.put(url, json={"cron": "every day"})
    assert bad.status_code == 422 and "five fields" in bad.json()["detail"]
    assert client.put("/api/v1/jobs/schedules/nope", json={}).status_code == 404
    assert client.put(url, content="x").status_code == 415

    off = client.put(url, json={"enabled": False}).json()
    assert off["enabled"] is False and off["next_run_at"] is None
    back = client.put(url, json={"enabled": True, "reset": True}).json()
    assert back["cron"] == "0 6 * * *" and back["next_run_at"]


def test_history_survives_restart_and_interrupted_runs_are_closed(settings: Settings) -> None:
    with TestClient(create_app(settings, serve_spa=False)) as client:
        started = client.post("/api/v1/jobs/schedules/sync_universe/run", json={}).json()
        assert wait_finished(client, started["id"])["state"] == "succeeded"
        client.put("/api/v1/jobs/schedules/sync_universe", json={"cron": "15 5 * * *"})
        storage: Storage = client.app.state.storage  # type: ignore[attr-defined]
        with storage.sessions.begin() as s:  # a run that was going when the app stopped
            s.add(JobRun(job_id="sync_universe", status="running", started_at=datetime.now(UTC)))

    with TestClient(create_app(settings, serve_spa=False)) as client:
        data = client.get("/api/v1/jobs/schedules").json()["data"]
        universe = next(s for s in data if s["kind"] == "sync_universe")
        assert universe["cron"] == "15 5 * * *"  # override kept
        assert universe["last_run"]["state"] == "failed"
        assert universe["last_run"]["message"] == INTERRUPTED
        storage = client.app.state.storage  # type: ignore[attr-defined]
        with storage.sessions() as s:
            runs = s.query(JobRun).filter_by(job_id="sync_universe").all()
            states = sorted(r.status for r in runs)
        assert states == ["failed", "succeeded"]
        # Bootstrap reruns it: the last saved run failed (interrupted).
        plan = client.post("/api/v1/jobs/bootstrap", json={}).json()["data"]
        assert plan[0]["job"]["kind"] == "sync_universe"


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    yield opened
    opened.close()


async def test_failed_scheduled_runs_retry_twice(storage: Storage) -> None:
    calls = 0

    async def flaky(handle: JobHandle) -> str:
        nonlocal calls
        calls += 1
        raise RuntimeError("boom")

    tracker = JobTracker()
    tracker.register(JobDefinition("sync_x", "X", None, flaky, schedule="0 1 * * *"))
    # In the future, so APScheduler never treats a retry as already due.
    now = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    scheduler = JobScheduler(tracker, storage.sessions, now=lambda: now)
    scheduler.start()
    try:
        for attempt, delay in [(0, 5), (1, 15)]:
            await scheduler._fire("sync_x", attempt)
            await asyncio.sleep(0.05)
            assert scheduler.pending_retry("sync_x") == now + timedelta(minutes=delay)
        await scheduler._fire("sync_x", 2)
        await asyncio.sleep(0.05)
        with storage.sessions() as s:
            runs = s.query(JobRun).filter_by(job_id="sync_x").all()
            assert [r.status for r in runs] == [JobState.FAILED.value] * 3
            assert runs[0].message == "Failed (RuntimeError)"
            assert s.get(Job, "sync_x") is not None
        # a manual run that fails is not retried
        scheduler._scheduler.remove_job("retry:sync_x")  # type: ignore[union-attr]
        await scheduler.run_now("sync_x")
        await asyncio.sleep(0.05)
        assert scheduler.pending_retry("sync_x") is None and calls == 4
    finally:
        scheduler.shutdown()
        await tracker.aclose()


def test_run_history_is_pruned_per_job(storage: Storage) -> None:
    from cerno.jobs.tracker import JobInfo

    log = RunLog(storage.sessions)
    start = datetime(2026, 11, 23, tzinfo=UTC)

    def finish(kind: str, i: int) -> None:
        at = start + timedelta(minutes=10 * i)
        info = JobInfo(
            id=f"{kind}-{i}", kind=kind, label=kind, state=JobState.SUCCEEDED,
            created_at=at, started_at=at, finished_at=at, message=f"run {i}",
        )  # fmt: skip
        log(info)

    finish("nightly", 0)
    for i in range(RUNS_KEPT + 5):
        finish("watcher", i)
    with storage.sessions() as s:
        runs = s.query(JobRun).filter_by(job_id="watcher").order_by(JobRun.started_at).all()
        assert len(runs) == RUNS_KEPT and runs[0].message == "run 5"
        assert s.query(JobRun).filter_by(job_id="nightly").count() == 1
