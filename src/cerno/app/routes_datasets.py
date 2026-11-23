# SPDX-License-Identifier: AGPL-3.0-or-later
"""Data Health (design system §5.10): datasets with freshness, rows, providers and checks."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from cerno.app.routes_health import app_mode
from cerno.app.routes_providers import require_json
from cerno.app.schemas import Envelope, Meta
from cerno.jobs.tracker import JobDefinition, JobInfo, JobTracker
from cerno.storage import Storage
from cerno.storage.datasets import BY_ID, DATASETS, DatasetStats, inspect

router = APIRouter(prefix="/api/v1", tags=["datasets"])
mutating = APIRouter(prefix="/api/v1", tags=["datasets"], dependencies=[Depends(require_json)])


class ProviderRows(BaseModel):
    provider: str
    rows: int


class CheckInfo(BaseModel):
    id: str
    label: str
    failed: int = Field(description="Rows failing the check (0 = passing).")


class DatasetHealth(BaseModel):
    id: str
    label: str
    description: str
    rows: int
    latest: datetime | None = Field(description="Newest value by the dataset's time column.")
    max_age_hours: float | None = Field(description="Older than this counts as stale.")
    providers: list[ProviderRows]
    checks: list[CheckInfo]
    status: str = Field(
        description='"ok", "stale", "failing", "empty", or "demo" (served from the bundled '
        "demo dataset, nothing stored yet)."
    )
    sync_available: bool = Field(description="A job can refresh this dataset now.")
    job: JobInfo | None = Field(default=None, description="Latest job filling this dataset.")


def _definition(tracker: JobTracker, dataset: str) -> JobDefinition | None:
    """The job that refreshes a dataset (a bootstrap one wins when several exist)."""
    defs = [d for d in tracker.definitions.values() if d.dataset == dataset]
    defs.sort(key=lambda d: not d.bootstrap)
    return defs[0] if defs else None


def _latest_job(tracker: JobTracker, dataset: str) -> JobInfo | None:
    jobs = [j for j in tracker.list() if j.dataset == dataset]
    return max(jobs, key=lambda j: j.created_at) if jobs else None


def _view(stats: DatasetStats, demo: bool, tracker: JobTracker) -> DatasetHealth:
    spec = stats.spec
    return DatasetHealth(
        id=spec.id,
        label=spec.label,
        description=spec.description,
        rows=stats.rows,
        latest=stats.latest,
        max_age_hours=spec.max_age.total_seconds() / 3600 if spec.max_age else None,
        providers=[ProviderRows(provider=p, rows=n) for p, n in stats.providers.items()],
        checks=[CheckInfo(id=c.id, label=c.label, failed=c.failed) for c in stats.checks],
        status="demo" if demo and stats.status == "empty" else stats.status,
        sync_available=_definition(tracker, spec.id) is not None,
        job=_latest_job(tracker, spec.id),
    )


@router.get("/datasets", response_model=Envelope[list[DatasetHealth]], operation_id="listDatasets")
async def list_datasets(request: Request) -> Envelope[list[DatasetHealth]]:
    """Every dataset with row count, freshness, providers and failed checks."""
    storage: Storage = request.app.state.storage
    tracker: JobTracker = request.app.state.jobs
    demo = app_mode(request.app.state.providers) == "demo"
    now = datetime.now(UTC)
    stats = await asyncio.to_thread(lambda: [inspect(storage.duck, d, now) for d in DATASETS])
    return Envelope(
        data=[_view(s, demo, tracker) for s in stats],
        meta=Meta(provider="cerno", fetched_at=now),
    )


@mutating.post("/datasets/{dataset_id}/sync", response_model=JobInfo, operation_id="syncDataset")
async def sync_dataset(dataset_id: str, request: Request) -> JobInfo:
    """Refresh one dataset now (returns the running job if one is already going)."""
    if dataset_id not in BY_ID:
        raise HTTPException(404, f"Unknown dataset {dataset_id!r}")
    tracker: JobTracker = request.app.state.jobs
    definition = _definition(tracker, dataset_id)
    if definition is None:
        raise HTTPException(409, f"{BY_ID[dataset_id].label} can't be synced in this version yet")
    return await tracker.launch(definition)
