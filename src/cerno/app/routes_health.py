# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request

from cerno import __version__
from cerno.app.schemas import Envelope, Health, Meta, StorageStatus
from cerno.core.settings import Settings
from cerno.providers import ProviderLayer
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["system"])


def app_mode(layer: ProviderLayer) -> str:
    """ "live" once a provider that needs a key is configured (from .env or the wizard).
    Keyless ones (demo, SEC EDGAR's User-Agent, OpenFIGI) don't make the app live."""
    keyed = (p for p in layer.registry.instances.values() if type(p).requires_key)
    return "live" if any(keyed) else "demo"


# Providers that auto-start without any user action; excluded from "configured" list.
_AUTO_PROVIDERS = {"demo", "ollama"}


def user_configured(layer: ProviderLayer) -> list[str]:
    """Providers the user set up; auto-providers (demo, Ollama) and ones with nothing
    to configure (OpenFIGI) are always on and not listed."""
    return sorted(
        pid
        for pid, p in layer.registry.instances.items()
        if pid not in _AUTO_PROVIDERS and type(p).config_schema.model_fields
    )


@router.get("/health", response_model=Envelope[Health], operation_id="getHealth")
async def health(request: Request) -> Envelope[Health]:
    """Liveness and basic configuration. Open even when a password is set."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    settings: Settings = request.app.state.settings
    checks = storage.check()
    providers = user_configured(layer)
    return Envelope(
        data=Health(
            status="ok" if all(checks.values()) else "degraded",
            version=__version__,
            mode=app_mode(layer),
            storage=StorageStatus(**checks),
            configured_providers=providers,
            demo=settings.cerno_demo,
        ),
        meta=Meta(provider="cerno", fetched_at=datetime.now(UTC)),
    )
