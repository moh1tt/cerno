# SPDX-License-Identifier: Apache-2.0
"""Cerno plugin SDK (Apache-2.0).

Public contract for third-party provider plugins. Licensed separately from the
application so plugins can use any license. See `provider.py` for an example.
"""

from cerno.plugin_sdk import schemas
from cerno.plugin_sdk.capabilities import SIGNATURES, Capability, CapabilitySignature
from cerno.plugin_sdk.errors import (
    AuthError,
    NotFoundError,
    PlanRestrictedError,
    ProviderError,
    RateLimitedError,
)
from cerno.plugin_sdk.provider import (
    PROVIDER_ID_RE,
    CapabilitySpec,
    Clock,
    Health,
    Latency,
    Provider,
    ProviderContext,
    RateLimit,
    SystemClock,
    Window,
)
from cerno.plugin_sdk.ws import WebSocket, WebSocketClosedError, WsConnect

__all__ = [
    "PROVIDER_ID_RE",
    "SIGNATURES",
    "AuthError",
    "Capability",
    "CapabilitySignature",
    "CapabilitySpec",
    "Clock",
    "Health",
    "Latency",
    "NotFoundError",
    "PlanRestrictedError",
    "Provider",
    "ProviderContext",
    "ProviderError",
    "RateLimit",
    "RateLimitedError",
    "SystemClock",
    "WebSocket",
    "WebSocketClosedError",
    "Window",
    "WsConnect",
    "schemas",
]
