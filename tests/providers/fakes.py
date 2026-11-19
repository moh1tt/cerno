# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake providers and clock for provider-layer tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    Provider,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import Bar, BarsRequest, Quote, QuotesRequest, StreamRequest


class FakeClock:
    def __init__(self, start: datetime = datetime(2026, 11, 18, 15, 0, tzinfo=UTC)) -> None:
        self.t = start

    def now(self) -> datetime:
        return self.t

    def advance(self, **kwargs: float) -> None:
        self.t += timedelta(**kwargs)


class KeyConfig(BaseModel):
    api_key: SecretStr


def bar(close: float = 100.0) -> Bar:
    return Bar(
        ts=datetime(2026, 11, 17, tzinfo=UTC), open=1, high=2, low=0.5, close=close, volume=10
    )


Behaviour = Callable[[Any], Any]


class ScriptedProvider(Provider):
    """Behaviour per capability is set per test: return a value or raise."""

    display_name = "Scripted"
    homepage = "https://example.com"
    signup_url = "https://example.com/signup"
    requires_key = True
    config_schema = KeyConfig
    rate_limits: ClassVar[tuple[RateLimit, ...]] = (RateLimit(100, Window.MINUTE),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec(quality=50),
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(latency=Latency.REALTIME),
        Capability.QUOTES_STREAM: CapabilitySpec(latency=Latency.REALTIME),
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.calls = 0
        self.behaviour: dict[Capability, Behaviour] = {
            Capability.BARS_DAILY: lambda _req: [bar()],
            Capability.QUOTES_SNAPSHOT: lambda req: [
                Quote(symbol=s, ts=datetime.now(UTC), last=1.0) for s in req.symbols
            ],
        }

    async def healthcheck(self) -> Health:
        return Health(ok=True)

    async def _run(self, capability: Capability, request: Any) -> Any:
        self.calls += 1
        result = self.behaviour[capability](request)
        if asyncio.iscoroutine(result):
            result = await result
        return result

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        result: list[Bar] = await self._run(Capability.BARS_DAILY, req)
        return result

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        result: list[Quote] = await self._run(Capability.QUOTES_SNAPSHOT, req)
        return result

    async def quotes_stream(self, req: StreamRequest) -> AsyncIterator[Quote]:
        for symbol in req.symbols:
            yield Quote(symbol=symbol, ts=datetime.now(UTC), last=1.0)


def scripted(provider_id: str, quality: int = 50, **overrides: Any) -> type[ScriptedProvider]:
    caps = dict(ScriptedProvider.capabilities)
    caps[Capability.BARS_DAILY] = CapabilitySpec(quality=quality)
    attrs = {"id": provider_id, "capabilities": caps, **overrides}
    return type(f"Scripted_{provider_id}", (ScriptedProvider,), attrs)
