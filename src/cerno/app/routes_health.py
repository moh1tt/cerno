# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request

from cerno import __version__
from cerno.app.schemas import Envelope, Health, Meta, StorageStatus
from cerno.providers import ProviderLayer
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health", response_model=Envelope[Health], operation_id="getHealth")
async def health(request: Request) -> Envelope[Health]:
    """Liveness and basic configuration. Open even when a password is set."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    checks = storage.check()
    # Configured from .env or the wizard. Demo is always on; sec_edgar alone (just a
    # User-Agent) doesn't make the app "live".
    providers = sorted(p for p in layer.registry.instances if p != "demo")
    live = any(p != "sec_edgar" for p in providers)
    return Envelope(
        data=Health(
            status="ok" if all(checks.values()) else "degraded",
            version=__version__,
            mode="live" if live else "demo",
            storage=StorageStatus(**checks),
            configured_providers=providers,
        ),
        meta=Meta(provider="cerno", fetched_at=datetime.now(UTC)),
    )
