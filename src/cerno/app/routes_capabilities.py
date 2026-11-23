# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk import Capability
from cerno.providers import ProviderLayer

router = APIRouter(prefix="/api/v1", tags=["providers"])


class RouteCandidate(BaseModel):
    id: str
    configured: bool = Field(description="Set up and enabled, so it takes part in routing.")


class CapabilityRoute(BaseModel):
    capability: str
    providers: list[str] = Field(description="Configured providers, in the order they're tried.")
    candidates: list[RouteCandidate] = Field(
        description="Every installed provider of this capability, in routing order."
    )
    custom: bool = Field(description="True when the user set this order in Settings.")


@router.get(
    "/capabilities", response_model=Envelope[list[CapabilityRoute]], operation_id="getCapabilities"
)
async def capabilities(request: Request) -> Envelope[list[CapabilityRoute]]:
    """Active provider chain per capability; capabilities with none are listed as missing."""
    layer: ProviderLayer = request.app.state.providers
    routes = []
    for c in Capability:
        chain = [p.id for p in layer.router.chain(c)]
        routes.append(
            CapabilityRoute(
                capability=c.value,
                providers=chain,
                candidates=[
                    RouteCandidate(id=pid, configured=pid in chain) for pid in layer.router.order(c)
                ],
                custom=c in layer.router.priorities,
            )
        )
    return Envelope(
        data=routes,
        meta=Meta(
            provider="cerno",
            fetched_at=datetime.now(UTC),
            missing_capabilities=layer.router.missing(list(Capability)),
        ),
    )
