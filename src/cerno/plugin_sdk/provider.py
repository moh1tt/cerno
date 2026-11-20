# SPDX-License-Identifier: Apache-2.0
"""The provider plugin contract (03-architecture §5.2).

Minimal plugin::

    class Config(BaseModel):
        api_key: SecretStr                       # read from env FOO_API_KEY

    class FooProvider(Provider):
        id = "foo"
        display_name = "Foo Data"
        homepage = "https://foo.example"
        signup_url = "https://foo.example/signup"
        terms_url = "https://foo.example/terms"
        requires_key = True
        config_schema = Config
        rate_limits = (RateLimit(calls=60, per=Window.MINUTE),)
        capabilities = {Capability.BARS_DAILY: CapabilitySpec(latency=Latency.EOD)}

        async def healthcheck(self) -> Health: ...
        async def bars_daily(self, req: BarsRequest) -> list[Bar]: ...

Register it in your package's `pyproject.toml`::

    [project.entry-points."cerno.providers"]
    foo = "cerno_provider_foo:FooProvider"
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar, Protocol

import httpx
from pydantic import BaseModel, Field

from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.ws import WsConnect, default_ws_connect

PROVIDER_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")


class Window(StrEnum):
    SECOND = "second"
    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    MONTH = "month"


@dataclass(frozen=True, slots=True)
class RateLimit:
    """At most `calls` within each fixed UTC-aligned `per` window."""

    calls: int
    per: Window

    def __post_init__(self) -> None:
        if self.calls < 1:
            raise ValueError("RateLimit.calls must be >= 1")


class Latency(StrEnum):
    REALTIME = "realtime"
    DELAYED = "delayed"  # e.g. 15-minute delayed quotes
    EOD = "eod"  # end-of-day
    STATIC = "static"  # reference / filings / generated


@dataclass(frozen=True, slots=True)
class CapabilitySpec:
    latency: Latency = Latency.EOD
    quality: int = 50
    """Higher wins when no user priority is set (0-100)."""
    cost: int = 1
    """Budget units consumed per call."""
    coverage: str = "US equities"
    max_ws_symbols: int | None = None
    """For streaming capabilities: symbols one connection may subscribe to."""
    notes: str = ""


class Health(BaseModel):
    ok: bool
    latency_ms: float | None = None
    plan: str | None = Field(default=None, description='Detected plan, e.g. "free".')
    message: str = ""
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(slots=True)
class ProviderContext:
    """Shared services the host hands to every provider."""

    http: httpx.AsyncClient
    clock: Clock = field(default_factory=SystemClock)
    user_agent: str = "cerno"
    ws_connect: WsConnect = default_ws_connect
    """Open a WebSocket for streaming capabilities (see `cerno.plugin_sdk.ws`)."""


class Provider:
    """Base class for data providers. Subclass and implement one method per capability."""

    id: ClassVar[str]
    display_name: ClassVar[str]
    homepage: ClassVar[str]
    signup_url: ClassVar[str | None] = None
    terms_url: ClassVar[str | None] = None
    requires_key: ClassVar[bool] = True
    config_schema: ClassVar[type[BaseModel]]
    capabilities: ClassVar[dict[Capability, CapabilitySpec]]
    rate_limits: ClassVar[tuple[RateLimit, ...]] = ()
    version: ClassVar[str] = "0.0.0"
    author: ClassVar[str] = ""

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        self.config = config
        self.ctx = ctx

    async def healthcheck(self) -> Health:
        """Verify credentials with one cheap call. Powers the setup wizard's Test button."""
        raise NotImplementedError

    async def aclose(self) -> None:
        """Release resources (websockets, etc.). The shared HTTP client is closed by the host."""

    def __repr__(self) -> str:  # never include config: it holds secrets
        return f"<{type(self).__name__} id={self.id!r}>"

    @classmethod
    def implements(cls, capability: Capability) -> bool:
        method = getattr(cls, capability.method_name, None)
        return callable(method)

    @classmethod
    def describe(cls) -> dict[str, Any]:
        return {
            "id": cls.id,
            "display_name": cls.display_name,
            "version": cls.version,
            "author": cls.author,
            "homepage": cls.homepage,
            "signup_url": cls.signup_url,
            "terms_url": cls.terms_url,
            "requires_key": cls.requires_key,
            "capabilities": sorted(c.value for c in cls.capabilities),
        }
