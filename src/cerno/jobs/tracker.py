# SPDX-License-Identifier: AGPL-3.0-or-later
"""Background job progress, published live on the `/ws` `jobs` channel (CLAUDE.md rule 3).

The tracker is the one place jobs report progress; the scheduler (P1-03) and the bootstrap
plan start jobs through it. State is in memory: running jobs plus a short history.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

Publish = Callable[[str, Any], Awaitable[int]]
CHANNEL = "jobs"
HISTORY = 50
HISTORY_PER_KIND = 10
"""Frequent jobs (the 10-minute filing watcher) mustn't push the others out."""
PROGRESS_INTERVAL = 0.25
"""Seconds between progress messages for one job; state changes are always sent."""


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    """Nothing to do, e.g. no provider offers the data it needs."""

    @property
    def finished(self) -> bool:
        return self in {JobState.SUCCEEDED, JobState.FAILED, JobState.SKIPPED}


class JobInfo(BaseModel):
    id: str
    kind: str = Field(description='Job type, e.g. "sync_universe".')
    label: str
    dataset: str | None = Field(default=None, description='Dataset it fills, e.g. "prices".')
    state: JobState
    done: int = 0
    total: int | None = Field(default=None, description="None while the size is unknown.")
    unit: str = "items"
    message: str = Field(default="", description="Plain-language status; never a traceback.")
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    eta_seconds: float | None = None
    next_run_at: datetime | None = None


class JobHandle:
    """What a running job uses to report progress."""

    def __init__(self, tracker: JobTracker, info: JobInfo) -> None:
        self._tracker = tracker
        self.info = info
        self._started = 0.0
        self._last_sent = 0.0

    @property
    def id(self) -> str:
        return self.info.id

    async def start(self, total: int | None = None, message: str = "") -> None:
        self._started = time.monotonic()
        self.info.state = JobState.RUNNING
        self.info.started_at = self._tracker.now()
        self.info.total = total if total is not None else self.info.total
        self.info.message = message
        await self._send(force=True)

    async def progress(
        self, done: int, total: int | None = None, message: str | None = None
    ) -> None:
        self.info.done = done
        if total is not None:
            self.info.total = total
        if message is not None:
            self.info.message = message
        self.info.eta_seconds = self._eta()
        await self._send()

    async def advance(self, n: int = 1, message: str | None = None) -> None:
        await self.progress(self.info.done + n, message=message)

    async def succeed(self, message: str = "") -> None:
        await self._finish(JobState.SUCCEEDED, message)

    async def fail(self, message: str) -> None:
        await self._finish(JobState.FAILED, message)

    async def skip(self, message: str) -> None:
        await self._finish(JobState.SKIPPED, message)

    async def _finish(self, state: JobState, message: str) -> None:
        self.info.state = state
        self.info.message = message
        self.info.finished_at = self._tracker.now()
        self.info.eta_seconds = None
        if state is JobState.SUCCEEDED and self.info.total is not None:
            self.info.done = self.info.total
        await self._send(force=True)

    def _eta(self) -> float | None:
        total, done = self.info.total, self.info.done
        elapsed = time.monotonic() - self._started
        if not total or done <= 0 or done >= total or elapsed <= 0:
            return None
        return round(elapsed / done * (total - done), 1)

    async def _send(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_sent < PROGRESS_INTERVAL:
            return
        self._last_sent = now
        await self._tracker.publish(self.info)


JobFn = Callable[[JobHandle], Awaitable[str | None]]
"""A job body: reports progress via the handle, returns a closing message (or None)."""


@dataclass(frozen=True, slots=True)
class JobDefinition:
    kind: str
    label: str
    dataset: str | None
    run: JobFn
    bootstrap: bool = False
    """Run by the setup wizard's "Bootstrapping" step."""
    schedule: str | None = None
    """Default cron (minute hour day month weekday, US/Eastern); users can change it."""
    retries: int = 2
    """Retries after a failed scheduled run (5 then 15 minutes later)."""
    enabled_by_default: bool = True
    """False for opt-in jobs (large downloads): off until the user turns them on."""
    note: str | None = None
    """One line for Settings → Jobs: what turning the job on costs or brings."""


class JobTracker:
    def __init__(self, publish: Publish | None = None) -> None:
        self._publish = publish
        self._listeners: list[Callable[[JobInfo], None]] = []
        self._jobs: dict[str, JobInfo] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self.definitions: dict[str, JobDefinition] = {}

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)

    def listen(self, listener: Callable[[JobInfo], None]) -> None:
        """Called on every update (state changes and throttled progress)."""
        self._listeners.append(listener)

    def register(self, definition: JobDefinition) -> None:
        self.definitions[definition.kind] = definition

    async def create(
        self,
        kind: str,
        label: str,
        *,
        dataset: str | None = None,
        total: int | None = None,
        unit: str = "items",
    ) -> JobHandle:
        info = JobInfo(
            id=uuid.uuid4().hex[:12],
            kind=kind,
            label=label,
            dataset=dataset,
            state=JobState.QUEUED,
            total=total,
            unit=unit,
            created_at=self.now(),
        )
        self._jobs[info.id] = info
        self._trim()
        await self.publish(info)
        return JobHandle(self, info)

    async def publish(self, info: JobInfo) -> None:
        if info.state.finished:
            self._trim()
        for listener in self._listeners:
            listener(info)
        if self._publish is not None:
            await self._publish(CHANNEL, info.model_dump(mode="json"))

    def list(self) -> list[JobInfo]:
        """Active jobs first (oldest first), then finished ones (newest first)."""
        jobs = list(self._jobs.values())
        active = [j for j in jobs if not j.state.finished]
        done = [j for j in jobs if j.state.finished]
        done.sort(key=lambda j: j.finished_at or j.created_at, reverse=True)
        return active + done

    def latest(self, kind: str) -> JobInfo | None:
        matching = [j for j in self._jobs.values() if j.kind == kind]
        return max(matching, key=lambda j: j.created_at) if matching else None

    def active(self, kind: str) -> JobInfo | None:
        latest = self.latest(kind)
        return latest if latest and not latest.state.finished else None

    async def launch(self, definition: JobDefinition) -> JobInfo:
        """Start a registered job in the background (or return the one already running)."""
        running = self.active(definition.kind)
        if running is not None:
            return running
        handle = await self.create(definition.kind, definition.label, dataset=definition.dataset)
        task = asyncio.create_task(self._run(definition, handle))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return handle.info

    async def _run(self, definition: JobDefinition, handle: JobHandle) -> None:
        await handle.start()
        try:
            message = await definition.run(handle)
        except asyncio.CancelledError:
            await handle.fail("Stopped")
            raise
        except Exception as exc:  # a job bug must surface as a message, not a traceback
            await handle.fail(f"Failed ({type(exc).__name__})")
            return
        if not handle.info.state.finished:
            await handle.succeed(message or "")

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def _trim(self) -> None:
        kept: dict[str, int] = {}
        total = 0
        for job in self.list():  # finished ones newest first
            if not job.state.finished:
                continue
            kept[job.kind] = kept.get(job.kind, 0) + 1
            total += 1
            if kept[job.kind] > HISTORY_PER_KIND or total > HISTORY:
                del self._jobs[job.id]
                total -= 1


# --- bootstrap plan (setup wizard step 4) -------------------------------------------------

DATASETS: tuple[tuple[str, str], ...] = (
    ("universe", "Universe"),
    ("prices", "Prices"),
    ("fundamentals", "Fundamentals"),
    ("news", "News"),
    ("factors", "Factors"),
    ("graph", "Graph"),
)


class BootstrapItem(BaseModel):
    dataset: str
    label: str
    job: JobInfo | None = Field(default=None, description="Latest job filling this dataset.")
    available: bool = Field(description="A job exists for this dataset in this version.")


def bootstrap_definitions(tracker: JobTracker) -> dict[str, JobDefinition]:
    """Bootstrap jobs by dataset (one per dataset; the last registered wins)."""
    return {d.dataset: d for d in tracker.definitions.values() if d.bootstrap and d.dataset}


def bootstrap_plan(tracker: JobTracker) -> list[BootstrapItem]:
    defs = bootstrap_definitions(tracker)
    items = []
    for dataset, label in DATASETS:
        d = defs.get(dataset)
        job = tracker.latest(d.kind) if d else None
        items.append(BootstrapItem(dataset=dataset, label=label, job=job, available=d is not None))
    return items
