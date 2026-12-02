# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tradier provider (OP-20..29): options chains, greeks, and expirations.

The Tradier sandbox (api.sandbox.tradier.com) is free and requires only a free
account signup.  Production (api.tradier.com) needs a brokerage or commission-free
developer account.

Auth: `Authorization: Bearer <token>` header.
"""

from __future__ import annotations

import contextlib
import time
from datetime import UTC, date, datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    Provider,
    ProviderContext,
    ProviderError,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import (
    OptionContract,
    OptionsRequest,
)
from cerno.providers.builtin._rest import RateGate, RestClient

SANDBOX_API = "https://sandbox.tradier.com/v1"
PROD_API = "https://api.tradier.com/v1"


class TradierConfig(BaseModel):
    api_key: SecretStr  # TRADIER_API_KEY
    sandbox: bool = True


class TradierProvider(Provider):
    id = "tradier"
    display_name = "Tradier"
    homepage = "https://tradier.com"
    signup_url = "https://developer.tradier.com/user/sign_up"
    terms_url = "https://tradier.com/legal"
    requires_key = True
    config_schema = TradierConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(120, Window.MINUTE),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.OPTIONS_EXPIRATIONS: CapabilitySpec(
            latency=Latency.DELAYED, quality=90, notes="Sandbox: unlimited; prod: developer plan"
        ),
        Capability.OPTIONS_CHAIN: CapabilitySpec(
            latency=Latency.DELAYED, quality=90, notes="Full chain with greeks"
        ),
        Capability.OPTIONS_GREEKS: CapabilitySpec(
            latency=Latency.DELAYED, quality=90, notes="Delta, gamma, theta, vega, rho"
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, TradierConfig)
        base = SANDBOX_API if config.sandbox else PROD_API
        self._api = RestClient(
            name="Tradier",
            base_url=base,
            ctx=ctx,
            limits=self.rate_limits,
            headers={
                "Authorization": f"Bearer {config.api_key.get_secret_value()}",
                "Accept": "application/json",
            },
            gate=RateGate(()),
        )

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            body = await self._api.get_json("markets/quotes", {"symbols": "AAPL"})
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not isinstance(body, dict) or "quotes" not in body:
            return Health(ok=False, message="Unexpected response from Tradier")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Token accepted")

    async def options_expirations(self, req: OptionsRequest) -> list[date]:
        body = await self._api.get_json(
            "markets/options/expirations",
            {"symbol": req.underlying.upper(), "includeAllRoots": "false", "strikes": "false"},
        )
        raw = body.get("expirations") if isinstance(body, dict) else None
        dates_raw = raw.get("date", []) if isinstance(raw, dict) else []
        result: list[date] = []
        for d in dates_raw if isinstance(dates_raw, list) else [dates_raw]:
            with contextlib.suppress(ValueError, TypeError):
                result.append(date.fromisoformat(d))
        return sorted(result)

    async def options_chain(self, req: OptionsRequest) -> list[OptionContract]:
        return await self._fetch_chain(req)

    async def options_greeks(self, req: OptionsRequest) -> list[OptionContract]:
        return await self._fetch_chain(req)

    async def _fetch_chain(self, req: OptionsRequest) -> list[OptionContract]:
        expiry = req.expiration
        if expiry is None:
            expirations = await self.options_expirations(req)
            if not expirations:
                return []
            expiry = expirations[0]

        body = await self._api.get_json(
            "markets/options/chains",
            {
                "symbol": req.underlying.upper(),
                "expiration": expiry.isoformat(),
                "greeks": "true",
            },
        )
        options_data = body.get("options") if isinstance(body, dict) else None
        raw_list = options_data.get("option", []) if isinstance(options_data, dict) else []
        if not isinstance(raw_list, list):
            raw_list = [raw_list]

        now = datetime.now(UTC)
        contracts: list[OptionContract] = []
        for r in raw_list:
            if not isinstance(r, dict):
                continue
            otype_raw: str = r.get("option_type", "")
            if otype_raw not in ("call", "put"):
                continue
            otype: Literal["call", "put"] = otype_raw  # type: ignore[assignment]
            if req.option_type != "both" and otype != req.option_type:
                continue
            greeks: dict[str, Any] = r.get("greeks") or {}
            oi = r.get("open_interest")
            if req.min_oi and (oi or 0) < req.min_oi:
                continue
            bid = r.get("bid")
            ask = r.get("ask")
            mid = ((bid or 0) + (ask or 0)) / 2 if bid is not None and ask is not None else None
            contracts.append(
                OptionContract(
                    symbol=r.get("symbol", ""),
                    underlying=req.underlying.upper(),
                    expiration=expiry,
                    strike=float(r.get("strike", 0)),
                    option_type=otype,
                    last=r.get("last"),
                    bid=bid,
                    ask=ask,
                    mid=mid,
                    volume=r.get("volume"),
                    open_interest=oi,
                    iv=greeks.get("smv_vol") or r.get("iv"),
                    delta=greeks.get("delta"),
                    gamma=greeks.get("gamma"),
                    theta=greeks.get("theta"),
                    vega=greeks.get("vega"),
                    rho=greeks.get("rho"),
                    itm=r.get("in_the_money"),
                    fetched_at=now,
                    provider=self.id,
                )
            )
        return contracts
