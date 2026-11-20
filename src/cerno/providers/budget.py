# SPDX-License-Identifier: AGPL-3.0-or-later
"""Per-provider call budgets (MD-5), persisted in SQLite so restarts don't reset daily caps.

Windows are fixed and aligned to UTC (minute, hour, day, month). A call is allowed only
if every declared window has room for its cost. Second-level windows are kept in memory.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session, sessionmaker

from cerno.plugin_sdk import Clock, RateLimit, SystemClock, Window
from cerno.storage.models import ProviderBudget


def window_start(window: Window, now: datetime) -> datetime:
    """Start of the fixed UTC window containing `now` (returned naive UTC)."""
    t = now.astimezone(UTC).replace(tzinfo=None) if now.tzinfo else now
    match window:
        case Window.SECOND:
            return t.replace(microsecond=0)
        case Window.MINUTE:
            return t.replace(second=0, microsecond=0)
        case Window.HOUR:
            return t.replace(minute=0, second=0, microsecond=0)
        case Window.DAY:
            return t.replace(hour=0, minute=0, second=0, microsecond=0)
        case Window.MONTH:
            return t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def window_end(window: Window, start: datetime) -> datetime:
    match window:
        case Window.SECOND:
            return start + timedelta(seconds=1)
        case Window.MINUTE:
            return start + timedelta(minutes=1)
        case Window.HOUR:
            return start + timedelta(hours=1)
        case Window.DAY:
            return start + timedelta(days=1)
        case Window.MONTH:
            return (start.replace(day=28) + timedelta(days=4)).replace(day=1)


@dataclass(frozen=True, slots=True)
class WindowUsage:
    window: Window
    limit: int
    used: int
    resets_at: datetime

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)


class BudgetManager:
    def __init__(
        self,
        sessions: sessionmaker[Session] | None = None,
        clock: Clock | None = None,
        overrides: Mapping[str, Sequence[RateLimit]] | None = None,
    ) -> None:
        self._sessions = sessions
        self._clock = clock or SystemClock()
        self._overrides = dict(overrides or {})
        self._limits: dict[str, tuple[RateLimit, ...]] = {}
        # (provider, window) -> (window_start, used)
        self._usage: dict[tuple[str, Window], tuple[datetime, int]] = {}
        self._lock = threading.Lock()

    def register(self, provider_id: str, limits: Sequence[RateLimit]) -> None:
        """Declare a provider's limits (user overrides for paid plans take precedence)."""
        effective = tuple(self._overrides.get(provider_id, limits))
        with self._lock:
            self._limits[provider_id] = effective
            self._load(provider_id)

    def limits(self, provider_id: str) -> tuple[RateLimit, ...]:
        return self._limits.get(provider_id, ())

    def usage(self, provider_id: str) -> list[WindowUsage]:
        now = self._clock.now()
        with self._lock:
            return [self._window_usage(provider_id, lim, now) for lim in self.limits(provider_id)]

    def can_spend(self, provider_id: str, cost: int = 1) -> bool:
        return all(u.remaining >= cost for u in self.usage(provider_id))

    def try_spend(self, provider_id: str, cost: int = 1) -> bool:
        """Atomically consume `cost` from every window, or nothing if any lacks room."""
        now = self._clock.now()
        with self._lock:
            limits = self.limits(provider_id)
            usages = [self._window_usage(provider_id, lim, now) for lim in limits]
            if any(u.remaining < cost for u in usages):
                return False
            for lim in limits:
                start = window_start(lim.per, now)
                _, used = self._current(provider_id, lim.per, start)
                self._usage[(provider_id, lim.per)] = (start, used + cost)
            self._persist(provider_id, now)
            return True

    def exhaust(self, provider_id: str, window: Window | None = None) -> None:
        """Mark a window full after the provider said 429 (default: the shortest window)."""
        now = self._clock.now()
        with self._lock:
            limits = self.limits(provider_id)
            if not limits:
                return
            order = list(Window)
            target = window or min((lim.per for lim in limits), key=order.index)
            for lim in limits:
                if lim.per == target:
                    self._usage[(provider_id, lim.per)] = (window_start(lim.per, now), lim.calls)
            self._persist(provider_id, now)

    def next_available(self, provider_id: str, cost: int = 1) -> datetime:
        """Earliest time a call of `cost` could be allowed (naive UTC)."""
        blocked = [u.resets_at for u in self.usage(provider_id) if u.remaining < cost]
        if blocked:
            return max(blocked)
        return window_start(Window.SECOND, self._clock.now())

    # --- internals ----------------------------------------------------------------------

    def _current(self, provider_id: str, window: Window, start: datetime) -> tuple[datetime, int]:
        stored = self._usage.get((provider_id, window))
        if stored is None or stored[0] != start:
            return start, 0
        return stored

    def _window_usage(self, provider_id: str, lim: RateLimit, now: datetime) -> WindowUsage:
        start = window_start(lim.per, now)
        _, used = self._current(provider_id, lim.per, start)
        return WindowUsage(lim.per, lim.calls, used, window_end(lim.per, start))

    def _load(self, provider_id: str) -> None:
        if self._sessions is None:
            return
        now = self._clock.now()
        month_start = window_start(Window.MONTH, now)
        with self._sessions.begin() as session:
            session.execute(
                delete(ProviderBudget).where(
                    ProviderBudget.provider_id == provider_id,
                    ProviderBudget.window_start < month_start,
                )
            )
            rows = session.scalars(
                select(ProviderBudget).where(ProviderBudget.provider_id == provider_id)
            ).all()
            for row in rows:
                win = Window(row.window)
                if row.window_start == window_start(win, now):
                    self._usage[(provider_id, win)] = (row.window_start, row.calls)

    def _persist(self, provider_id: str, now: datetime) -> None:
        if self._sessions is None:
            return
        with self._sessions.begin() as session:
            for lim in self.limits(provider_id):
                if lim.per is Window.SECOND:
                    continue
                start, used = self._current(provider_id, lim.per, window_start(lim.per, now))
                stmt = insert(ProviderBudget).values(
                    provider_id=provider_id, window=lim.per.value, window_start=start, calls=used
                )
                session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["provider_id", "window", "window_start"],
                        set_={"calls": used},
                    )
                )
