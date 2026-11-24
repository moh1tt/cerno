# SPDX-License-Identifier: AGPL-3.0-or-later
"""In-process scheduler and run history (03-architecture §8; MD-22).

- Job definitions carry a default cron (US/Eastern). Users can change the cron or turn a
  job off; overrides live in the SQLite `job` table.
- Every run is recorded in `job_run` (start, finish, outcome, message), so history and
  "last run" survive restarts. Runs still marked running at startup were interrupted.
- A scheduled run that fails is retried twice (5, then 15 minutes later).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from cerno.jobs.tracker import JobDefinition, JobInfo, JobState, JobTracker
from cerno.storage.models import Job, JobRun

ET = ZoneInfo("America/New_York")
RETRY_DELAYS = (timedelta(minutes=5), timedelta(minutes=15))
RUNS_KEPT = 200
"""Run history kept per job (the filing watcher alone runs 144 times a day)."""
INTERRUPTED = "Interrupted: Cerno stopped while this was running"


def parse_cron(expr: str) -> CronTrigger:
    """A 5-field cron in US/Eastern; raises ValueError with a readable message."""
    fields = expr.split()
    if len(fields) != 5:
        raise ValueError("Use five fields: minute hour day-of-month month day-of-week")
    try:
        return CronTrigger.from_crontab(" ".join(fields), timezone=ET)
    except (ValueError, KeyError) as exc:
        raise ValueError(f"Not a valid schedule ({exc})") from None


class RunInfo(BaseModel):
    state: JobState
    message: str
    started_at: datetime
    finished_at: datetime | None = None


class ScheduleInfo(BaseModel):
    kind: str
    label: str
    dataset: str | None = None
    cron: str | None = Field(description="Current cron (US/Eastern); None = runs on demand only.")
    default_cron: str | None
    enabled: bool
    note: str | None = Field(default=None, description="What the job costs or brings.")
    next_run_at: datetime | None = None
    last_run: RunInfo | None = None


def _aware(value: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; values are stored in UTC."""
    return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


class RunLog:
    """Writes run starts and outcomes to `job_run` (state changes only, not progress)."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        enabled_by_default: Callable[[str], bool] = lambda _kind: True,
    ) -> None:
        self._sessions = sessions
        self._enabled_by_default = enabled_by_default
        """A new job row's `enabled`: running an opt-in job once must not schedule it."""
        self._rows: dict[str, int] = {}
        self._known_jobs: set[str] = set()

    def mark_interrupted(self) -> int:
        with self._sessions.begin() as s:
            result = s.execute(
                update(JobRun)
                .where(JobRun.status.in_([JobState.QUEUED.value, JobState.RUNNING.value]))
                .values(
                    status=JobState.FAILED.value,
                    message=INTERRUPTED,
                    finished_at=datetime.now(UTC),
                )
            )
            return int(getattr(result, "rowcount", 0) or 0)

    def ensure_job(self, s: Session, kind: str) -> Job:
        job = s.get(Job, kind)
        if job is None:
            job = Job(id=kind, schedule=None, enabled=self._enabled_by_default(kind))
            s.add(job)
            s.flush()
        return job

    def __call__(self, info: JobInfo) -> None:
        if info.state is JobState.QUEUED:
            return
        row_id = self._rows.get(info.id)
        if row_id is not None and not info.state.finished:
            return  # progress on a run already recorded
        with self._sessions.begin() as s:
            if info.kind not in self._known_jobs:
                self.ensure_job(s, info.kind)
                self._known_jobs.add(info.kind)
            run = s.get(JobRun, row_id) if row_id is not None else None
            if run is None:
                run = JobRun(job_id=info.kind, started_at=info.started_at or info.created_at)
                s.add(run)
            run.status = info.state.value
            run.message = info.message
            run.progress = (info.done / info.total) if info.total else 0.0
            if info.state.finished:
                run.finished_at = info.finished_at
            s.flush()
            if info.state.finished:
                self._prune(s, info.kind)
            if info.state.finished:
                self._rows.pop(info.id, None)
            else:
                self._rows[info.id] = run.id

    @staticmethod
    def _prune(s: Session, kind: str) -> None:
        keep = (
            select(JobRun.id)
            .where(JobRun.job_id == kind)
            .order_by(JobRun.started_at.desc(), JobRun.id.desc())
            .limit(RUNS_KEPT)
        )
        s.execute(delete(JobRun).where(JobRun.job_id == kind, JobRun.id.not_in(keep)))

    def last(self, s: Session, kind: str) -> RunInfo | None:
        run = s.scalars(
            select(JobRun).where(JobRun.job_id == kind).order_by(JobRun.started_at.desc()).limit(1)
        ).first()
        if run is None:
            return None
        started = _aware(run.started_at)
        assert started is not None
        return RunInfo(
            state=JobState(run.status),
            message=run.message or "",
            started_at=started,
            finished_at=_aware(run.finished_at),
        )


class JobScheduler:
    def __init__(
        self,
        tracker: JobTracker,
        sessions: sessionmaker[Session],
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.tracker = tracker

        def default(kind: str) -> bool:
            definition = tracker.definitions.get(kind)
            return definition.enabled_by_default if definition else True

        self.log = RunLog(sessions, default)
        self._sessions = sessions
        self._now = now
        self._scheduler: AsyncIOScheduler | None = None
        self._attempt: dict[str, tuple[str, int]] = {}
        """Run id → (kind, attempt) for scheduled runs, to retry failures."""
        tracker.listen(self.log)
        tracker.listen(self._retry_on_failure)

    # --- lifecycle --------------------------------------------------------------------

    def start(self) -> None:
        self.log.mark_interrupted()
        self._scheduler = AsyncIOScheduler(timezone=ET)
        self._scheduler.start()
        for definition in self.tracker.definitions.values():
            self._apply(definition)

    def shutdown(self) -> None:
        if self._scheduler is not None and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
        self._scheduler = None

    # --- queries ----------------------------------------------------------------------

    def _settings(self, s: Session, definition: JobDefinition) -> tuple[str | None, bool]:
        job = s.get(Job, definition.kind)
        if job is None:
            return definition.schedule, definition.enabled_by_default
        return (job.schedule or definition.schedule), job.enabled

    def schedules(self) -> list[ScheduleInfo]:
        out = []
        with self._sessions() as s:
            for d in self.tracker.definitions.values():
                cron, enabled = self._settings(s, d)
                out.append(
                    ScheduleInfo(
                        kind=d.kind,
                        label=d.label,
                        dataset=d.dataset,
                        cron=cron,
                        default_cron=d.schedule,
                        enabled=enabled,
                        note=d.note,
                        next_run_at=self.next_run(d.kind),
                        last_run=self.log.last(s, d.kind),
                    )
                )
        return out

    def get(self, kind: str) -> ScheduleInfo:
        for info in self.schedules():
            if info.kind == kind:
                return info
        raise KeyError(kind)

    def next_run(self, kind: str) -> datetime | None:
        job = self._scheduler.get_job(f"cron:{kind}") if self._scheduler else None
        when: datetime | None = job.next_run_time if job else None
        return when.astimezone(UTC) if when else None

    # --- changes ----------------------------------------------------------------------

    def update(
        self,
        kind: str,
        *,
        cron: str | None = None,
        enabled: bool | None = None,
        reset: bool = False,
    ) -> ScheduleInfo:
        """Change a job's schedule (`reset` restores the default) or turn it on/off."""
        definition = self.tracker.definitions[kind]
        if cron is not None:
            parse_cron(cron)
        with self._sessions.begin() as s:
            job = self.log.ensure_job(s, kind)
            if reset:
                job.schedule = None
            elif cron is not None:
                normalized = " ".join(cron.split())
                job.schedule = None if normalized == definition.schedule else normalized
            if enabled is not None:
                job.enabled = enabled
        self._apply(definition)
        return self.get(kind)

    async def run_now(self, kind: str) -> JobInfo:
        return await self.tracker.launch(self.tracker.definitions[kind])

    def _apply(self, definition: JobDefinition) -> None:
        if self._scheduler is None:
            return
        job_id = f"cron:{definition.kind}"
        if self._scheduler.get_job(job_id):
            self._scheduler.remove_job(job_id)
        with self._sessions() as s:
            cron, enabled = self._settings(s, definition)
        if not cron or not enabled:
            return
        self._scheduler.add_job(
            self._fire,
            parse_cron(cron),
            args=[definition.kind, 0],
            id=job_id,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )

    async def _fire(self, kind: str, attempt: int) -> None:
        definition = self.tracker.definitions.get(kind)
        if definition is None:
            return
        info = await self.tracker.launch(definition)
        self._attempt[info.id] = (kind, attempt)

    def _retry_on_failure(self, info: JobInfo) -> None:
        if not info.state.finished:
            return
        kind, attempt = self._attempt.pop(info.id, (None, 0))
        if kind is None or info.state is not JobState.FAILED or self._scheduler is None:
            return
        definition = self.tracker.definitions.get(kind)
        if definition is None or attempt >= min(definition.retries, len(RETRY_DELAYS)):
            return
        when = self._now() + RETRY_DELAYS[attempt]
        self._scheduler.add_job(
            self._fire,
            DateTrigger(run_date=when),
            args=[kind, attempt + 1],
            id=f"retry:{kind}",
            replace_existing=True,
        )

    def pending_retry(self, kind: str) -> datetime | None:
        job = self._scheduler.get_job(f"retry:{kind}") if self._scheduler else None
        when: Any = job.next_run_time if job else None
        return when.astimezone(UTC) if when else None
