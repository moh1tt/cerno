# SPDX-License-Identifier: AGPL-3.0-or-later
"""Twelve Data provider (P4-1): 800 free credits/day, 50+ global exchanges.

Free plan: 8 requests/minute, 800 credits/day. Daily and intraday bars are
unadjusted (adjusted series requires a paid plan). Quotes are real-time delayed
15-20 minutes. Global coverage: US, EU, APAC, Forex, Crypto, ETFs.

Auth: `apikey` query parameter (never in auth headers).
Twelve Data may return HTTP 200 with `{"status":"error","code":4xx}` for quota
and auth errors — parse.check_error handles this before returning data.
"""

from __future__ import annotations

import time
from datetime import UTC, date
from typing import Any, ClassVar

from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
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
from cerno.plugin_sdk.schemas import (
    Bar,
    BarsRequest,
    IntradayBarsRequest,
    Profile,
    Quote,
    QuotesRequest,
    SearchRequest,
    SecurityRef,
    SymbolRequest,
)
from cerno.providers.builtin._rest import RestClient
from cerno.providers.builtin.twelvedata import parse

API = "https://api.twelvedata.com"

INTERVAL_MAP = {1: "1min", 5: "5min", 15: "15min", 30: "30min", 60: "1h"}
# Maximum symbols in a single /quote batch request.
QUOTE_BATCH = 120


class TwelveDataConfig(BaseModel):
    api_key: SecretStr  # TWELVEDATA_API_KEY


class TwelveDataProvider(Provider):
    id = "twelvedata"
    display_name = "Twelve Data"
    homepage = "https://twelvedata.com"
    signup_url = "https://twelvedata.com/apikey"
    terms_url = "https://twelvedata.com/terms"
    requires_key = True
    config_schema = TwelveDataConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(8, Window.MINUTE), RateLimit(800, Window.DAY))
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec(
            latency=Latency.EOD,
            quality=80,
            notes="Unadjusted; global markets; up to 5 000 bars per request",
        ),
        Capability.BARS_INTRADAY: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=70,
            notes="1/5/15/30/60-min; 15-20 min delay on free plan",
        ),
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=70,
            notes="Batched up to 120 symbols; 15-20 min delay on free plan",
        ),
        Capability.REFERENCE_PROFILE: CapabilitySpec(latency=Latency.STATIC, quality=65),
        Capability.REFERENCE_SEARCH: CapabilitySpec(
            latency=Latency.STATIC,
            quality=70,
            notes="Global symbol search across 50+ exchanges",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, TwelveDataConfig)
        self._api = RestClient(
            name="Twelve Data",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            # Key goes in a query param; _rest scrubs it from logs via SECRET_PARAM_RE.
            params={"apikey": config.api_key.get_secret_value()},
        )

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        body = await self._api.get_json(path, params)
        parse.check_error(body)
        return body

    # --- healthcheck -------------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            body = await self._get("api_usage")
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not isinstance(body, dict):
            return Health(ok=False, message="Unexpected response from Twelve Data")
        latency = (time.perf_counter() - started) * 1000
        current = body.get("current_usage", "?")
        limit = body.get("plan_limit", "?")
        return Health(ok=True, latency_ms=round(latency, 1),
                      message=f"Credits used: {current}/{limit}")  # fmt: skip

    # --- bars --------------------------------------------------------------------------------

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        body = await self._get(
            "time_series",
            {
                "symbol": req.symbol.upper(),
                "interval": "1day",
                "start_date": req.start.isoformat(),
                "end_date": req.end.isoformat(),
                "outputsize": 5000,
                "order": "ASC",
            },
        )
        values = body.get("values") if isinstance(body, dict) else None
        if not values:
            raise NotFoundError(f"Twelve Data has no daily bars for {req.symbol} in this range")
        return parse.bars(values)

    async def bars_intraday(self, req: IntradayBarsRequest) -> list[Bar]:
        interval = INTERVAL_MAP.get(req.interval_minutes, "5min")
        body = await self._get(
            "time_series",
            {
                "symbol": req.symbol.upper(),
                "interval": interval,
                "start_date": req.start.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                "end_date": req.end.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
                "outputsize": 5000,
                "order": "ASC",
            },
        )
        if not isinstance(body, dict):
            raise NotFoundError(f"Twelve Data has no intraday bars for {req.symbol}")
        meta = body.get("meta") or {}
        exchange_tz = meta.get("exchange_timezone") if isinstance(meta, dict) else None
        values = body.get("values") or []
        bars = [b for b in parse.intraday(values, exchange_tz) if req.start <= b.ts <= req.end]
        if not bars:
            raise NotFoundError(f"Twelve Data has no intraday bars for {req.symbol} in this range")
        return bars

    # --- quotes ------------------------------------------------------------------------------

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        symbols = list(dict.fromkeys(s.upper() for s in req.symbols))
        out: list[Quote] = []
        for start in range(0, len(symbols), QUOTE_BATCH):
            batch = symbols[start : start + QUOTE_BATCH]
            body = await self._get("quote", {"symbol": ",".join(batch)})
            out.extend(parse.quotes(body, batch))
        if not out:
            raise NotFoundError("Twelve Data has no quotes for these symbols")
        return out

    # --- reference ---------------------------------------------------------------------------

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        body = await self._get("profile", {"symbol": req.symbol.upper()})
        result = parse.profile(body) if isinstance(body, dict) else None
        if result is None:
            raise NotFoundError(f"Twelve Data has no profile for {req.symbol}")
        return result

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        body = await self._get("symbol_search", {"symbol": req.query, "outputsize": 60})
        return parse.search(body, req.limit)

    # --- helpers -----------------------------------------------------------------------------

    @staticmethod
    def _today(ctx: ProviderContext) -> date:
        return ctx.clock.now().astimezone(UTC).date()
