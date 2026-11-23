# SPDX-License-Identifier: AGPL-3.0-or-later
"""Built-in job bodies, bound to the app's providers and storage (03-architecture §8)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from cerno.jobs.tracker import JobDefinition, JobHandle, JobTracker
from cerno.jobs.universe import apply_plan, load_existing, plan_universe
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import SecurityRef, UniverseRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.storage import Storage

ET = ZoneInfo("America/New_York")


def _failure(layer: ProviderLayer, error: AllProvidersFailedError) -> str:
    """The first provider's plain-language failure (never raw exception text)."""
    for attempt in error.attempts:
        failure = layer.router.last_failure.get(attempt.provider)
        if failure:
            return failure.message
    return "No provider answered"


def sync_universe(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    async def run(handle: JobHandle) -> str:
        await handle.start(message="Fetching the company list")
        try:
            routed = await layer.router.call(
                Capability.REFERENCE_UNIVERSE,
                UniverseRequest(security_types=["common", "adr"]),
                use_cache=False,
            )
        except MissingCapabilityError:
            await handle.skip("No provider offers a company list")
            return ""
        except AllProvidersFailedError as error:
            await handle.fail(_failure(layer, error))
            return ""
        refs: list[SecurityRef] = routed.data
        await handle.progress(0, len(refs), f"Matching {len(refs):,} listings")
        existing = await asyncio.to_thread(load_existing, storage.duck)
        plan = plan_universe(existing, refs)
        today = datetime.now(ET).date()
        await asyncio.to_thread(apply_plan, storage.duck, plan, today)
        provider = layer.registry.get(routed.provider)
        source = type(provider).display_name if provider else routed.provider
        handle.info.unit = "listings"
        return f"{plan.summary(len(plan.issuers))} · from {source}"

    return JobDefinition(
        "sync_universe",
        "Universe",
        "universe",
        run,
        bootstrap=True,
        schedule="0 6 * * *",
    )


def register_builtin_jobs(tracker: JobTracker, layer: ProviderLayer, storage: Storage) -> None:
    tracker.register(sync_universe(layer, storage))
