# SPDX-License-Identifier: AGPL-3.0-or-later
"""Provider layer: discovery, config, budgets, circuit breaking, caching and routing.

Only `providers/builtin/*` and external plugins talk to vendor APIs; everything else
goes through `CapabilityRouter`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

import httpx

from cerno import __version__
from cerno.core.secrets import SecretBox
from cerno.plugin_sdk import Clock, Health, Provider, ProviderContext, SystemClock
from cerno.providers.budget import BudgetManager
from cerno.providers.cache import ResponseCache
from cerno.providers.circuit import CircuitBreaker
from cerno.providers.config_store import ProviderConfigStore, StoredProvider
from cerno.providers.registry import ProviderRegistry, discover, load_environ
from cerno.providers.router import CapabilityRouter, MissingCapabilityError, Routed
from cerno.storage import Storage


@dataclass(slots=True)
class ProviderLayer:
    http: httpx.AsyncClient
    registry: ProviderRegistry
    router: CapabilityRouter
    store: ProviderConfigStore | None = None
    """Saved settings; None when running without storage (tests, `cerno doctor`)."""
    checks: dict[str, tuple[datetime, Health]] = field(default_factory=dict)
    """Last healthcheck result per provider (from the Test button), in memory only."""

    async def apply(self, provider_id: str) -> None:
        """Reload one provider from the environment + saved settings."""
        stored = self.store.get(provider_id) if self.store else StoredProvider()
        await self.registry.reconfigure(provider_id, stored)
        self.router.provider_changed(provider_id)

    async def aclose(self) -> None:
        await self.registry.aclose()
        await self.http.aclose()


def build_provider_layer(
    storage: Storage | None,
    *,
    classes: Iterable[type[Provider]] | None = None,
    environ: Mapping[str, str] | None = None,
    clock: Clock | None = None,
    use_keyring: bool = True,
) -> ProviderLayer:
    clock = clock or SystemClock()
    user_agent = f"cerno/{__version__} (+https://github.com/moh1tt/cerno)"
    http = httpx.AsyncClient(
        timeout=httpx.Timeout(10.0, connect=5.0),
        headers={"User-Agent": user_agent},
        follow_redirects=True,
    )
    ctx = ProviderContext(http=http, clock=clock, user_agent=user_agent)
    store = None
    if storage is not None:
        data_dir = storage.data_dir
        store = ProviderConfigStore(
            storage.sessions, lambda: SecretBox.open(data_dir, use_keyring=use_keyring)
        )
    registry = ProviderRegistry(
        discover().values() if classes is None else classes,
        load_environ() if environ is None else environ,
        ctx,
        store.load() if store else None,
    )
    sessions = storage.sessions if storage else None
    router = CapabilityRouter(
        registry,
        BudgetManager(sessions, clock),
        CircuitBreaker(clock=clock),
        ResponseCache(sessions, clock),
        priorities=store.priorities() if store else None,
        clock=clock,
    )
    return ProviderLayer(http, registry, router, store)


__all__ = [
    "CapabilityRouter",
    "MissingCapabilityError",
    "ProviderLayer",
    "Routed",
    "build_provider_layer",
]
