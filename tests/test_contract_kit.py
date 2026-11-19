# SPDX-License-Identifier: AGPL-3.0-or-later
"""The contract kit applied to example plugins (and shown failing on a broken one)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar

import pytest
from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    NotFoundError,
    Provider,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import Bar, BarsRequest, MacroObservation, MacroRequest
from cerno.plugin_sdk.testing import ProviderContract

CASSETTES = Path(__file__).parent / "fixtures" / "cassettes"


class FakeHttpConfig(BaseModel):
    api_key: SecretStr


class FakeHttpProvider(Provider):
    """A typical keyed HTTP provider, replayed from cassettes."""

    id = "fake_http"
    display_name = "Fake Market Data"
    homepage = "https://fake-market.example"
    signup_url = "https://fake-market.example/signup"
    terms_url = "https://fake-market.example/terms"
    config_schema = FakeHttpConfig
    rate_limits = (RateLimit(60, Window.MINUTE), RateLimit(250, Window.DAY))
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec(latency=Latency.EOD, quality=60)
    }
    BASE = "https://api.fake-market.example/v1"

    def _headers(self) -> dict[str, str]:
        assert isinstance(self.config, FakeHttpConfig)
        return {"Authorization": f"Bearer {self.config.api_key.get_secret_value()}"}

    async def healthcheck(self) -> Health:
        r = await self.ctx.http.get(f"{self.BASE}/status", headers=self._headers())
        body = r.json()
        return Health(ok=r.status_code == 200, plan=body.get("plan"))

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        r = await self.ctx.http.get(
            f"{self.BASE}/bars/{req.symbol}",
            params={"from": req.start.isoformat(), "to": req.end.isoformat()},
            headers=self._headers(),
        )
        if r.status_code == 404:
            raise NotFoundError(req.symbol)
        return [
            Bar(
                ts=datetime.fromisoformat(row["d"]).replace(tzinfo=UTC),
                open=row["o"],
                high=row["h"],
                low=row["l"],
                close=row["c"],
                volume=row["v"],
            )
            for row in r.json()["bars"]
        ]


class TestFakeHttpContract(ProviderContract):
    provider_cls = FakeHttpProvider
    config = FakeHttpConfig(api_key=SecretStr("test-key-not-real"))
    samples: ClassVar = {
        Capability.BARS_DAILY: BarsRequest(
            symbol="AAPL", start=date(2026, 11, 16), end=date(2026, 11, 17)
        )
    }
    cassette_dir = CASSETTES / "fake_http"


class NoConfig(BaseModel):
    pass


class OfflineProvider(Provider):
    """A keyless, offline provider (like the demo plugin)."""

    id = "offline_example"
    display_name = "Offline Example"
    homepage = "https://example.com"
    requires_key = False
    config_schema = NoConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.MACRO_SERIES: CapabilitySpec(latency=Latency.STATIC)
    }

    async def healthcheck(self) -> Health:
        return Health(ok=True, plan="local")

    async def macro_series(self, req: MacroRequest) -> list[MacroObservation]:
        return [MacroObservation(date=date(2026, 1, 1), value=4.2)]


class TestOfflineContract(ProviderContract):
    provider_cls = OfflineProvider
    config = NoConfig()
    samples: ClassVar = {Capability.MACRO_SERIES: MacroRequest(series_id="DGS10")}


# --- the kit must catch broken plugins -------------------------------------------------


class LeakyConfig(BaseModel):
    api_key: str  # should be SecretStr


class BrokenProvider(Provider):
    id = "Broken-Id"
    display_name = ""
    homepage = "http://insecure.example"
    config_schema = LeakyConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec()
    }

    def bars_daily(self, req: BarsRequest) -> list[Bar]:  # not async
        return []


class BrokenContract(ProviderContract):
    provider_cls = BrokenProvider
    config = LeakyConfig(api_key="x")


@pytest.mark.parametrize(
    "check",
    [
        "test_metadata",
        "test_config_schema_protects_secrets",
        "test_implements_declared_capabilities",
        "test_samples_cover_capabilities",
    ],
)
def test_kit_rejects_broken_provider(check: str) -> None:
    with pytest.raises(AssertionError):
        getattr(BrokenContract(), check)()


class NetworkingOffline(OfflineProvider):
    id = "networking_offline"

    async def healthcheck(self) -> Health:
        await self.ctx.http.get("https://example.com/")
        return Health(ok=True)


async def test_kit_blocks_network_without_cassettes() -> None:
    class Contract(ProviderContract):
        provider_cls = NetworkingOffline
        config = NoConfig()

    with pytest.raises(AssertionError, match="Network access in contract tests"):
        await Contract().test_healthcheck()
