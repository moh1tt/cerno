# SPDX-License-Identifier: AGPL-3.0-or-later
"""Background jobs (M1 §4 `GET /api/v1/jobs`) and the setup wizard's bootstrap step (§5.9).

Live updates arrive on the `/ws` `jobs` channel as `JobInfo` objects; these endpoints give
the current picture on page load.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from cerno.app.routes_providers import require_json
from cerno.app.schemas import Envelope, Meta
from cerno.jobs.scheduler import JobScheduler, ScheduleInfo
from cerno.jobs.tracker import (
    BootstrapItem,
    JobInfo,
    JobState,
    JobTracker,
    bootstrap_definitions,
    bootstrap_plan,
)

router = APIRouter(prefix="/api/v1", tags=["jobs"])
mutating = APIRouter(prefix="/api/v1", tags=["jobs"], dependencies=[Depends(require_json)])


def _tracker(request: Request) -> JobTracker:
    tracker: JobTracker = request.app.state.jobs
    return tracker


def _envelope[T](data: T) -> Envelope[T]:
    return Envelope(data=data, meta=Meta(provider="cerno", fetched_at=datetime.now(UTC)))


@router.get("/jobs", response_model=Envelope[list[JobInfo]], operation_id="listJobs")
async def list_jobs(request: Request) -> Envelope[list[JobInfo]]:
    """Running and queued jobs, then recently finished ones."""
    return _envelope(_tracker(request).list())


@router.get(
    "/jobs/bootstrap",
    response_model=Envelope[list[BootstrapItem]],
    operation_id="getBootstrap",
)
async def get_bootstrap(request: Request) -> Envelope[list[BootstrapItem]]:
    """Datasets the first sync fills, with the latest job for each (nothing is started)."""
    return _envelope(bootstrap_plan(_tracker(request)))


@mutating.post(
    "/jobs/bootstrap",
    response_model=Envelope[list[BootstrapItem]],
    operation_id="startBootstrap",
)
async def start_bootstrap(request: Request) -> Envelope[list[BootstrapItem]]:
    """Start the first sync: bootstrap jobs that never ran, or whose last run failed.

    Skipped jobs (nothing to do, e.g. no provider) are left for the scheduler to rerun when
    providers change, so reopening the wizard doesn't pile up identical skipped runs.
    """
    tracker = _tracker(request)
    scheduler = _scheduler(request)
    for definition in bootstrap_definitions(tracker).values():
        latest = tracker.latest(definition.kind)
        # After a restart the in-memory list is empty: fall back to the saved history.
        state = latest.state if latest else _last_state(scheduler, definition.kind)
        if state is None or state is JobState.FAILED:
            await tracker.launch(definition)
    return _envelope(bootstrap_plan(tracker))


def _last_state(scheduler: JobScheduler, kind: str) -> JobState | None:
    last = scheduler.get(kind).last_run
    return last.state if last else None


def _scheduler(request: Request) -> JobScheduler:
    scheduler: JobScheduler = request.app.state.scheduler
    return scheduler


def _known(request: Request, kind: str) -> None:
    if kind not in _tracker(request).definitions:
        raise HTTPException(404, f"Unknown job {kind!r}")


class ScheduleUpdate(BaseModel):
    cron: str | None = Field(
        default=None,
        description='Five-field cron in US/Eastern, e.g. "0 6 * * 1-5".',
        max_length=120,
    )
    enabled: bool | None = None
    reset: bool = Field(default=False, description="Go back to the default schedule.")


@router.get(
    "/jobs/schedules",
    response_model=Envelope[list[ScheduleInfo]],
    operation_id="listJobSchedules",
)
async def list_schedules(request: Request) -> Envelope[list[ScheduleInfo]]:
    """Every job with its schedule, next run and last run (history survives restarts)."""
    return _envelope(_scheduler(request).schedules())


@mutating.put(
    "/jobs/schedules/{kind}", response_model=ScheduleInfo, operation_id="updateJobSchedule"
)
async def update_schedule(kind: str, body: ScheduleUpdate, request: Request) -> ScheduleInfo:
    """Change when a job runs, reset it to the default, or turn it off/on."""
    _known(request, kind)
    try:
        return _scheduler(request).update(
            kind, cron=body.cron, enabled=body.enabled, reset=body.reset
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@mutating.post("/jobs/schedules/{kind}/run", response_model=JobInfo, operation_id="runJobNow")
async def run_now(kind: str, request: Request) -> JobInfo:
    """Run a job now (returns the running one if it's already going)."""
    _known(request, kind)
    return await _scheduler(request).run_now(kind)
