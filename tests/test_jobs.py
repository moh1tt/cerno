# SPDX-License-Identifier: AGPL-3.0-or-later
"""Job tracker, `GET /api/v1/jobs`, bootstrap plan, and live updates on `/ws` `jobs`."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cerno.jobs import tracker as tracker_mod
from cerno.jobs.tracker import JobDefinition, JobHandle, JobState, JobTracker, bootstrap_plan


class Recorder:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def __call__(self, channel: str, data: Any) -> int:
        assert channel == "jobs"
        self.sent.append(data)
        return 1


async def test_lifecycle_is_published_and_progress_is_throttled() -> None:
    rec = Recorder()
    tracker = JobTracker(publish=rec)
    job = await tracker.create("sync_x", "Sync X", dataset="prices", unit="symbols")
    await job.start(total=100)
    for i in range(1, 51):
        await job.progress(i)
    await job.succeed("100 symbols")
    states = [m["state"] for m in rec.sent]
    assert states[0] == "queued" and states[1] == "running" and states[-1] == "succeeded"
    assert len(rec.sent) < 10  # 50 progress calls within 250 ms collapse to a few messages
    final = rec.sent[-1]
    assert final["done"] == 100 and final["eta_seconds"] is None and final["finished_at"]
    assert tracker.list()[0].message == "100 symbols"


async def test_eta_from_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    monkeypatch.setattr(tracker_mod.time, "monotonic", lambda: now[0])
    job = await JobTracker().create("k", "K")
    await job.start(total=40)  # t=0
    now[0] = 10.0
    await job.progress(10)  # 1 item/s → 30 s left
    assert job.info.eta_seconds == 30.0


async def test_launch_dedupes_and_hides_tracebacks() -> None:
    gate = asyncio.Event()

    async def slow(handle: JobHandle) -> str:
        await gate.wait()
        return "done"

    async def broken(handle: JobHandle) -> str:
        raise RuntimeError("secret detail /home/user/.cerno")

    tracker = JobTracker()
    first = await tracker.launch(JobDefinition("slow", "Slow", None, slow))
    again = await tracker.launch(JobDefinition("slow", "Slow", None, slow))
    assert again.id == first.id
    bad = await tracker.launch(JobDefinition("bad", "Bad", None, broken))
    gate.set()
    for _ in range(5):
        await asyncio.sleep(0)
    assert tracker.latest("slow").state is JobState.SUCCEEDED  # type: ignore[union-attr]
    failed = tracker.latest("bad")
    assert failed is not None and failed.id == bad.id
    assert failed.state is JobState.FAILED and failed.message == "Failed (RuntimeError)"
    await tracker.aclose()


async def test_history_is_bounded_and_active_first() -> None:
    tracker = JobTracker()
    running = await tracker.create("live", "Live")
    await running.start()
    for i in range(tracker_mod.HISTORY + 5):
        h = await tracker.create(f"k{i}", "K")
        await h.skip("nothing to do")
    jobs = tracker.list()
    assert jobs[0].id == running.id
    assert len(jobs) == tracker_mod.HISTORY + 1


async def test_frequent_jobs_keep_only_their_latest_runs() -> None:
    tracker = JobTracker()
    nightly = await tracker.create("nightly", "Nightly")
    await nightly.succeed("done")
    for _ in range(tracker_mod.HISTORY * 2):  # e.g. the 10-minute filing watcher
        h = await tracker.create("watcher", "Watcher")
        await h.succeed("0 reports filed")
    kinds = [j.kind for j in tracker.list()]
    assert kinds.count("watcher") == tracker_mod.HISTORY_PER_KIND
    assert "nightly" in kinds


def test_plan_lists_every_dataset() -> None:
    async def noop(handle: JobHandle) -> None:
        return None

    tracker = JobTracker()
    tracker.register(JobDefinition("sync_universe", "Universe", "universe", noop, bootstrap=True))
    tracker.register(JobDefinition("nightly", "Nightly", "prices", noop))  # not bootstrap
    plan = {i.dataset: i for i in bootstrap_plan(tracker)}
    assert list(plan) == ["universe", "prices", "fundamentals", "news", "factors", "graph"]
    assert plan["universe"].available and not plan["prices"].available
    assert plan["universe"].job is None


def test_api_before_any_run(client: TestClient) -> None:
    assert client.get("/api/v1/jobs").json()["data"] == []
    plan = client.get("/api/v1/jobs/bootstrap").json()["data"]
    assert len(plan) == 6 and not any(i["job"] for i in plan)
    assert [i["dataset"] for i in plan if i["available"]] == ["universe"]  # built in
    assert client.post("/api/v1/jobs/bootstrap", content="x").status_code == 415


def test_bootstrap_runs_jobs_and_streams_progress(client: TestClient) -> None:
    async def universe(handle: JobHandle) -> str:
        await handle.start(total=2)
        await handle.advance()
        return "2 companies"

    tracker: JobTracker = client.app.state.jobs  # type: ignore[attr-defined]
    tracker.register(JobDefinition("sync_universe", "Universe", "universe", universe, True))
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"op": "sub", "ch": ["jobs"]})
        assert ws.receive_json()["op"] == "ack"
        plan = client.post("/api/v1/jobs/bootstrap", json={}).json()["data"]
        assert plan[0]["available"] and plan[0]["job"]["kind"] == "sync_universe"
        states = []
        while not states or states[-1] != "succeeded":
            msg = ws.receive_json()
            assert msg["ch"] == "jobs"
            states.append(msg["data"]["state"])
        assert states[0] == "queued" and "running" in states
    listed = client.get("/api/v1/jobs").json()["data"]
    assert listed[0]["message"] == "2 companies" and listed[0]["done"] == 2
    # finished well → a second bootstrap doesn't rerun it
    again = client.post("/api/v1/jobs/bootstrap", json={}).json()["data"]
    assert again[0]["job"]["id"] == listed[0]["id"]


def test_bootstrap_reruns_failed_but_not_skipped(client: TestClient) -> None:
    async def broken(handle: JobHandle) -> None:
        raise ValueError

    async def nothing(handle: JobHandle) -> None:
        await handle.skip("No news provider configured")

    tracker: JobTracker = client.app.state.jobs  # type: ignore[attr-defined]
    tracker.register(JobDefinition("sync_prices", "Prices", "prices", broken, True))
    tracker.register(JobDefinition("sync_news", "News", "news", nothing, True))

    def finished() -> dict[str, dict[str, Any]]:
        for _ in range(50):
            plan = {
                i["dataset"]: i["job"] for i in client.get("/api/v1/jobs/bootstrap").json()["data"]
            }
            if plan["prices"]["finished_at"] and plan["news"]["finished_at"]:
                return plan
            client.portal.call(asyncio.sleep, 0.01)  # type: ignore[attr-defined]
        raise AssertionError("jobs did not finish")

    client.post("/api/v1/jobs/bootstrap", json={})
    first = finished()
    assert first["prices"]["state"] == "failed" and first["news"]["state"] == "skipped"
    client.post("/api/v1/jobs/bootstrap", json={})
    second = finished()
    assert second["prices"]["id"] != first["prices"]["id"]  # retried
    assert second["news"]["id"] == first["news"]["id"]  # left alone
