# SPDX-License-Identifier: AGPL-3.0-or-later
"""Provider discovery (entry points `cerno.providers`, MD-2) and configuration from env (MD-7).

Config fields map to env vars as `<PROVIDER_ID>_<FIELD>` (e.g. `finnhub.api_key` →
`FINNHUB_API_KEY`) unless the field declares a string `validation_alias`.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from importlib.metadata import entry_points
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ValidationError

from cerno.plugin_sdk import PROVIDER_ID_RE, Capability, Provider, ProviderContext
from cerno.providers.config_store import StoredProvider

log = logging.getLogger(__name__)
ENTRY_POINT_GROUP = "cerno.providers"


class ProviderState(StrEnum):
    READY = "ready"
    MISSING_CONFIG = "missing_config"
    INVALID_CONFIG = "invalid_config"
    DISABLED = "disabled"
    UNREADABLE = "unreadable"
    """Keys were saved in the app but can't be decrypted on this machine."""


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    id: str
    state: ProviderState
    missing: tuple[str, ...] = ()
    """Env var names that need a value (names only, never values)."""
    error: str | None = None


def validate_provider_class(obj: object) -> type[Provider]:
    if not (isinstance(obj, type) and issubclass(obj, Provider)):
        raise TypeError(f"{obj!r} is not a Provider subclass")
    pid = getattr(obj, "id", None)
    if not isinstance(pid, str) or not PROVIDER_ID_RE.match(pid):
        raise TypeError(f"{obj.__name__}.id must match {PROVIDER_ID_RE.pattern}")
    for attr in ("display_name", "homepage", "config_schema", "capabilities"):
        if not hasattr(obj, attr):
            raise TypeError(f"{obj.__name__} is missing `{attr}`")
    return obj


def discover() -> dict[str, type[Provider]]:
    """Load every installed provider plugin. Broken plugins are logged and skipped."""
    found: dict[str, type[Provider]] = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            cls = validate_provider_class(ep.load())
        except Exception:
            log.exception("Skipping provider plugin %r: failed to load", ep.value)
            continue
        if cls.id in found:
            log.warning("Duplicate provider id %r from %r; keeping the first", cls.id, ep.value)
            continue
        found[cls.id] = cls
    return found


def env_name(provider_id: str, field_name: str, alias: object) -> str:
    return alias.upper() if isinstance(alias, str) else f"{provider_id}_{field_name}".upper()


def load_environ(dotenv_path: Path | None = Path(".env")) -> dict[str, str]:
    """Environment for provider config: `.env` values overridden by real env vars."""
    merged: dict[str, str] = {}
    if dotenv_path is not None and dotenv_path.is_file():
        merged.update({k.upper(): v for k, v in dotenv_values(dotenv_path).items() if v})
    merged.update({k.upper(): v for k, v in os.environ.items() if v})
    return merged


def config_vars(cls: type[Provider]) -> dict[str, str]:
    """Config field name → env var name, in declaration order."""
    return {
        name: env_name(cls.id, name, info.validation_alias)
        for name, info in cls.config_schema.model_fields.items()
    }


def load_config(
    cls: type[Provider], environ: Mapping[str, str]
) -> tuple[BaseModel | None, ProviderStatus]:
    schema = cls.config_schema
    values: dict[str, str] = {}
    missing: list[str] = []
    for name, info in schema.model_fields.items():
        var = env_name(cls.id, name, info.validation_alias)
        if var in environ:
            values[name] = environ[var]
        elif info.is_required():
            missing.append(var)
    if missing:
        return None, ProviderStatus(cls.id, ProviderState.MISSING_CONFIG, tuple(missing))
    try:
        config = schema.model_validate(values, by_name=True)
    except ValidationError as exc:
        fields = ", ".join(str(e["loc"][0]) for e in exc.errors() if e["loc"])
        message = f"invalid value for: {fields}" if fields else "invalid configuration"
        return None, ProviderStatus(cls.id, ProviderState.INVALID_CONFIG, error=message)
    return config, ProviderStatus(cls.id, ProviderState.READY)


class ProviderRegistry:
    """Installed provider classes plus the instances that are configured and usable.

    Config comes from `environ` (`.env` + real env vars) merged over values saved in the
    app (`stored`); the environment wins field by field.
    """

    def __init__(
        self,
        classes: Iterable[type[Provider]],
        environ: Mapping[str, str],
        ctx: ProviderContext,
        stored: Mapping[str, StoredProvider] | None = None,
    ) -> None:
        self.classes: dict[str, type[Provider]] = {}
        self.instances: dict[str, Provider] = {}
        self.statuses: dict[str, ProviderStatus] = {}
        self.environ = dict(environ)
        self.ctx = ctx
        for cls in classes:
            validate_provider_class(cls)
            self.classes[cls.id] = cls
            self._configure(cls, (stored or {}).get(cls.id, StoredProvider()))

    def _configure(self, cls: type[Provider], stored: StoredProvider) -> None:
        if not stored.enabled:
            self.statuses[cls.id] = ProviderStatus(cls.id, ProviderState.DISABLED)
            return
        merged = {**stored.values, **self.environ}
        config, status = load_config(cls, merged)
        if config is None and stored.unreadable and status.state is ProviderState.MISSING_CONFIG:
            status = ProviderStatus(
                cls.id,
                ProviderState.UNREADABLE,
                status.missing,
                "Saved keys can't be decrypted on this machine; enter them again",
            )
        self.statuses[cls.id] = status
        if config is not None:
            self.instances[cls.id] = cls(config, self.ctx)

    async def reconfigure(self, provider_id: str, stored: StoredProvider) -> None:
        """Rebuild one provider after its saved config changed."""
        cls = self.classes[provider_id]
        old = self.instances.pop(provider_id, None)
        if old is not None:
            try:
                await old.aclose()
            except Exception:
                log.exception("Error closing provider %s", provider_id)
        self._configure(cls, stored)

    def env_managed(self, provider_id: str) -> set[str]:
        """Env var names of this provider that come from the environment (read-only)."""
        return {v for v in config_vars(self.classes[provider_id]).values() if v in self.environ}

    def get(self, provider_id: str) -> Provider | None:
        return self.instances.get(provider_id)

    def supporting(self, capability: Capability) -> list[Provider]:
        return [p for p in self.instances.values() if capability in type(p).capabilities]

    async def aclose(self) -> None:
        for provider in self.instances.values():
            try:
                await provider.aclose()
            except Exception:
                log.exception("Error closing provider %s", provider.id)
