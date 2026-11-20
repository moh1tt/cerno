# SPDX-License-Identifier: AGPL-3.0-or-later
"""Provider settings saved from the app (MD-3, MD-7): keys, enabled flag, routing order.

Keys are stored per provider as `{ENV_VAR_NAME: value}`, encrypted with `SecretBox`, so
they merge with the environment using the same names as `.env`. Environment values
always win (the API refuses to overwrite them).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from cerno.core.secrets import SecretBox, SecretsUnavailableError
from cerno.plugin_sdk import Capability
from cerno.storage.models import ProviderConfig, Setting

PRIORITIES_KEY = "routing.priorities"


@dataclass(slots=True)
class StoredProvider:
    enabled: bool = True
    values: dict[str, str] = field(default_factory=dict)
    unreadable: bool = False
    """Saved keys exist but can't be decrypted (encryption key lost or changed)."""


class ProviderConfigStore:
    def __init__(
        self, sessions: sessionmaker[Session], box: SecretBox | Callable[[], SecretBox]
    ) -> None:
        """`box` may be a factory: the keychain is then only opened once a key is
        actually saved or read, not on every start."""
        self._sessions = sessions
        self._box_or_factory = box

    @property
    def _box(self) -> SecretBox:
        if not isinstance(self._box_or_factory, SecretBox):
            self._box_or_factory = self._box_or_factory()
        return self._box_or_factory

    def load(self) -> dict[str, StoredProvider]:
        out: dict[str, StoredProvider] = {}
        with self._sessions() as s:
            for row in s.scalars(select(ProviderConfig)):
                entry = StoredProvider(enabled=row.enabled)
                if row.secrets_encrypted:
                    try:
                        entry.values = self._box.decrypt(row.secrets_encrypted)
                    except SecretsUnavailableError:
                        entry.unreadable = True
                out[row.provider_id] = entry
        return out

    def get(self, provider_id: str) -> StoredProvider:
        return self.load().get(provider_id, StoredProvider())

    def _row(self, s: Session, provider_id: str) -> ProviderConfig:
        row = s.get(ProviderConfig, provider_id)
        if row is None:
            row = ProviderConfig(provider_id=provider_id, enabled=True, options={})
            s.add(row)
        return row

    def save_values(self, provider_id: str, values: Mapping[str, str | None]) -> None:
        """Set (or, with None/empty, remove) saved values; other saved values are kept."""
        current = self.get(provider_id)
        merged = {} if current.unreadable else dict(current.values)
        for var, value in values.items():
            if value:
                merged[var] = value
            else:
                merged.pop(var, None)
        with self._sessions.begin() as s:
            row = self._row(s, provider_id)
            row.secrets_encrypted = self._box.encrypt(merged) if merged else None

    def clear(self, provider_id: str) -> None:
        with self._sessions.begin() as s:
            row = s.get(ProviderConfig, provider_id)
            if row is not None:
                row.secrets_encrypted = None

    def set_enabled(self, provider_id: str, enabled: bool) -> None:
        with self._sessions.begin() as s:
            self._row(s, provider_id).enabled = enabled

    def priorities(self) -> dict[Capability, list[str]]:
        with self._sessions() as s:
            row = s.get(Setting, PRIORITIES_KEY)
            raw = row.value if row else {}
        known = {c.value: c for c in Capability}
        return {
            known[k]: [str(p) for p in v]
            for k, v in raw.items()
            if k in known and isinstance(v, list)
        }

    def set_priority(self, capability: Capability, providers: Sequence[str]) -> None:
        with self._sessions.begin() as s:
            row = s.get(Setting, PRIORITIES_KEY)
            value = dict(row.value) if row else {}
            if providers:
                value[capability.value] = list(providers)
            else:
                value.pop(capability.value, None)
            if row is None:
                s.add(Setting(key=PRIORITIES_KEY, value=value))
            else:
                row.value = value  # reassign so SQLAlchemy sees the JSON change
