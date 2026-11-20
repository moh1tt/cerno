# SPDX-License-Identifier: AGPL-3.0-or-later
"""Response cache: in-memory LRU in front of a persistent SQLite table.

Keys hash the capability and the normalized request, so re-opening a ticker after a
restart costs zero provider calls while the entry is fresh.
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session, sessionmaker

from cerno.plugin_sdk import Capability, Clock, SystemClock
from cerno.plugin_sdk.schemas import Model
from cerno.providers.ttl import expires_at
from cerno.storage.models import ResponseCacheEntry


@dataclass(frozen=True, slots=True)
class CachedResponse:
    value: Any
    provider: str
    fetched_at: datetime
    expires_at: datetime


def cache_key(capability: Capability, request: Model) -> str:
    raw = f"{capability.value}|{type(request).__name__}|{request.model_dump_json()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


class ResponseCache:
    def __init__(
        self,
        sessions: sessionmaker[Session] | None = None,
        clock: Clock | None = None,
        memory_size: int = 2048,
    ) -> None:
        self._sessions = sessions
        self._clock = clock or SystemClock()
        self._memory: OrderedDict[str, CachedResponse] = OrderedDict()
        self._memory_size = memory_size
        self._adapters: dict[Capability, TypeAdapter[Any]] = {}

    def _adapter(self, capability: Capability) -> TypeAdapter[Any]:
        if capability not in self._adapters:
            self._adapters[capability] = TypeAdapter(capability.signature.response)
        return self._adapters[capability]

    def get(self, capability: Capability, request: Model) -> CachedResponse | None:
        key = cache_key(capability, request)
        now = self._clock.now()
        hit = self._memory.get(key)
        if hit is None and self._sessions is not None:
            with self._sessions() as session:
                row = session.get(ResponseCacheEntry, key)
                if row is not None:
                    hit = CachedResponse(
                        value=self._adapter(capability).validate_json(row.payload),
                        provider=row.provider,
                        fetched_at=_aware(row.fetched_at),
                        expires_at=_aware(row.expires_at),
                    )
                    self._remember(key, hit)
        if hit is None:
            return None
        if hit.expires_at <= now:
            self._memory.pop(key, None)
            return None
        self._memory.move_to_end(key)
        return hit

    def set(
        self, capability: Capability, request: Model, provider: str, value: Any
    ) -> CachedResponse | None:
        now = self._clock.now()
        expiry = expires_at(capability, now)
        if expiry is None:
            return None
        entry = CachedResponse(value, provider, now, expiry)
        key = cache_key(capability, request)
        self._remember(key, entry)
        if self._sessions is not None:
            payload = self._adapter(capability).dump_json(value).decode()
            values = {
                "key": key,
                "capability": capability.value,
                "provider": provider,
                "fetched_at": _naive(now),
                "expires_at": _naive(expiry),
                "payload": payload,
            }
            with self._sessions.begin() as session:
                stmt = insert(ResponseCacheEntry).values(**values)
                session.execute(stmt.on_conflict_do_update(index_elements=["key"], set_=values))
        return entry

    def purge_expired(self) -> int:
        """Delete stale rows; returns how many were removed."""
        if self._sessions is None:
            return 0
        with self._sessions.begin() as session:
            result = session.execute(
                delete(ResponseCacheEntry).where(
                    ResponseCacheEntry.expires_at <= _naive(self._clock.now())
                )
            )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    def _remember(self, key: str, entry: CachedResponse) -> None:
        self._memory[key] = entry
        self._memory.move_to_end(key)
        while len(self._memory) > self._memory_size:
            self._memory.popitem(last=False)
