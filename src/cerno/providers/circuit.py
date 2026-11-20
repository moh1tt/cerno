# SPDX-License-Identifier: AGPL-3.0-or-later
"""Per-provider circuit breaker (MD-4): open for 5 minutes after 5 consecutive failures."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from cerno.plugin_sdk import Clock, SystemClock


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(slots=True)
class _Circuit:
    failures: int = 0
    open_until: datetime | None = None
    half_open: bool = False


class CircuitBreaker:
    def __init__(
        self,
        threshold: int = 5,
        cooldown: timedelta = timedelta(minutes=5),
        clock: Clock | None = None,
    ) -> None:
        self.threshold = threshold
        self.cooldown = cooldown
        self._clock = clock or SystemClock()
        self._circuits: dict[str, _Circuit] = {}

    def _get(self, provider_id: str) -> _Circuit:
        return self._circuits.setdefault(provider_id, _Circuit())

    def state(self, provider_id: str) -> CircuitState:
        c = self._get(provider_id)
        if c.open_until is None:
            return CircuitState.CLOSED
        if self._clock.now() < c.open_until:
            return CircuitState.OPEN
        return CircuitState.HALF_OPEN

    def allow(self, provider_id: str) -> bool:
        """Closed → yes. Open → no. Cooldown elapsed → allow one trial call (half-open)."""
        state = self.state(provider_id)
        if state is CircuitState.CLOSED:
            return True
        c = self._get(provider_id)
        if state is CircuitState.HALF_OPEN and not c.half_open:
            c.half_open = True
            return True
        return False

    def success(self, provider_id: str) -> None:
        self._circuits[provider_id] = _Circuit()

    def failure(self, provider_id: str) -> None:
        c = self._get(provider_id)
        c.failures += 1
        if c.half_open or c.failures >= self.threshold:
            self.trip(provider_id)

    def trip(self, provider_id: str) -> None:
        c = self._get(provider_id)
        c.open_until = self._clock.now() + self.cooldown
        c.half_open = False
