# SPDX-License-Identifier: AGPL-3.0-or-later
"""FRED provider (MD-1): free key, macro series from the St. Louis Fed.

Returns the *current* vintage of a series (FRED's default real-time period). Revised
series such as GDP therefore show today's numbers for past dates; vintages (ALFRED) are
not exposed by `macro.series` yet. FRED marks missing observations with ".", which
becomes `value=None`.

Auth: `api_key` query parameter (FRED accepts nothing else); `_rest` redacts it.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any, ClassVar

import httpx
from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    AuthError,
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    NotFoundError,
    Provider,
    ProviderContext,
    ProviderError,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import MacroObservation, MacroRequest
from cerno.providers.builtin._rest import RestClient

API = "https://api.stlouisfed.org/fred"
SERIES_ID_MAX = 40


class FredConfig(BaseModel):
    api_key: SecretStr  # FRED_API_KEY


def classify(r: httpx.Response) -> ProviderError | None:
    """FRED answers a bad key *and* an unknown series with HTTP 400 + `error_message`."""
    try:
        message = str(r.json().get("error_message") or "")
    except (ValueError, AttributeError):
        return None
    text = message.lower()
    if "api_key" in text or "api key" in text:
        return AuthError("FRED rejected the API key")
    if "does not exist" in text:
        return NotFoundError("FRED has no such series")
    return None


def _value(raw: Any) -> float | None:
    try:
        return float(raw) if raw not in (None, "", ".") else None
    except (TypeError, ValueError):
        return None


def observations(body: Any) -> list[MacroObservation]:
    rows = body.get("observations") if isinstance(body, dict) else None
    out = []
    for row in rows or []:
        try:
            day = date.fromisoformat(str(row.get("date")))
        except ValueError:
            continue
        out.append(MacroObservation(date=day, value=_value(row.get("value"))))
    return out


class FredProvider(Provider):
    id = "fred"
    display_name = "FRED (St. Louis Fed)"
    homepage = "https://fred.stlouisfed.org"
    signup_url = "https://fredaccount.stlouisfed.org/apikeys"
    terms_url = "https://fred.stlouisfed.org/legal/"
    requires_key = True
    config_schema = FredConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(120, Window.MINUTE),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.MACRO_SERIES: CapabilitySpec(
            latency=Latency.EOD,
            quality=95,
            notes="800k+ series: rates, inflation, employment, spreads (current vintage)",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, FredConfig)
        self._api = RestClient(
            name="FRED",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            params={"api_key": config.api_key.get_secret_value(), "file_type": "json"},
            classify=classify,
        )

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            body = await self._api.get_json("series", {"series_id": "DGS10"})
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not isinstance(body, dict) or not body.get("seriess"):
            return Health(ok=False, message="Unexpected response from FRED")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Key accepted")

    async def macro_series(self, req: MacroRequest) -> list[MacroObservation]:
        series = req.series_id.strip().upper()
        if not series or len(series) > SERIES_ID_MAX or not series.replace("_", "").isalnum():
            raise NotFoundError("Not a FRED series id")
        params = {
            "series_id": series,
            "observation_start": req.start.isoformat() if req.start else None,
            "observation_end": req.end.isoformat() if req.end else None,
        }
        result = observations(await self._api.get_json("series/observations", params))
        if not result:
            raise NotFoundError(f"FRED has no observations for {series} in this range")
        return result
