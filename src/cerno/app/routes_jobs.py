# SPDX-License-Identifier: AGPL-3.0-or-later
"""Background jobs (M1 §4 `GET /api/v1/jobs`) and the setup wizard's bootstrap step (§5.9).

Live updates arrive on the `/ws` `jobs` channel as `JobInfo` objects; these endpoints give
the current picture on page load.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request

from cerno.app.routes_providers import require_json
from cerno.app.schemas import Envelope, Meta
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
    for definition in bootstrap_definitions(tracker).values():
        latest = tracker.latest(definition.kind)
        if latest is None or latest.state is JobState.FAILED:
            await tracker.launch(definition)
    return _envelope(bootstrap_plan(tracker))
