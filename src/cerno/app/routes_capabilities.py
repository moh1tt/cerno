# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk import Capability
from cerno.providers import ProviderLayer

router = APIRouter(prefix="/api/v1", tags=["providers"])


class CapabilityRoute(BaseModel):
    capability: str
    providers: list[str] = Field(description="Configured providers, in the order they're tried.")


@router.get(
    "/capabilities", response_model=Envelope[list[CapabilityRoute]], operation_id="getCapabilities"
)
async def capabilities(request: Request) -> Envelope[list[CapabilityRoute]]:
    """Active provider chain per capability; capabilities with none are listed as missing."""
    layer: ProviderLayer = request.app.state.providers
    routes = [
        CapabilityRoute(capability=c.value, providers=[p.id for p in layer.router.chain(c)])
        for c in Capability
    ]
    return Envelope(
        data=routes,
        meta=Meta(
            provider="cerno",
            fetched_at=datetime.now(UTC),
            missing_capabilities=layer.router.missing(list(Capability)),
        ),
    )
