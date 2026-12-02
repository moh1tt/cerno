# SPDX-License-Identifier: AGPL-3.0-or-later
"""Polygon.io (now Massive) provider (MD-1): free key, 5 requests/minute.

The free "Basic" plan covers end-of-day aggregates (2 years), reference data, splits,
dividends and news. Snapshots, real-time and intraday need a paid plan, so they are not
declared here; a 403 "not entitled" on anything else marks just that capability
restricted (see the router). Paid-plan capabilities can be added in a later version.

Auth: `Authorization: Bearer <key>` header (never in the URL).
"""

from __future__ import annotations

import contextlib
import time
from datetime import UTC, date, datetime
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
    Adjustment,
    Bar,
    BarsRequest,
    Dividend,
    NewsItem,
    NewsRequest,
    OptionContract,
    OptionsRequest,
    Profile,
    SearchRequest,
    SecurityRef,
    Split,
    SymbolRangeRequest,
    SymbolRequest,
)
from cerno.providers.builtin._rest import RateGate, RestClient
from cerno.providers.builtin.polygon import parse

API = "https://api.polygon.io"
PAGE_LIMIT = 1000


class PolygonConfig(BaseModel):
    api_key: SecretStr  # POLYGON_API_KEY


class PolygonProvider(Provider):
    id = "polygon"
    display_name = "Polygon.io (Massive)"
    homepage = "https://polygon.io"
    signup_url = "https://polygon.io/dashboard/signup"
    terms_url = "https://polygon.io/legal/terms"
    requires_key = True
    config_schema = PolygonConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(5, Window.MINUTE),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec(
            latency=Latency.EOD, quality=90, notes="2 years on the free plan; raw or split-adjusted"
        ),
        Capability.CORPORATE_SPLITS: CapabilitySpec(latency=Latency.EOD, quality=85),
        Capability.CORPORATE_DIVIDENDS: CapabilitySpec(latency=Latency.EOD, quality=85),
        Capability.REFERENCE_PROFILE: CapabilitySpec(latency=Latency.STATIC, quality=75),
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=75),
        Capability.NEWS_HEADLINES: CapabilitySpec(latency=Latency.DELAYED, quality=65),
        Capability.OPTIONS_EXPIRATIONS: CapabilitySpec(
            latency=Latency.DELAYED, quality=80, notes="Requires Stocks Starter plan or above"
        ),
        Capability.OPTIONS_CHAIN: CapabilitySpec(
            latency=Latency.DELAYED, quality=80, notes="Snapshot; greeks on paid plans"
        ),
        Capability.OPTIONS_GREEKS: CapabilitySpec(
            latency=Latency.DELAYED, quality=80, notes="Requires Stocks Starter plan or above"
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, PolygonConfig)
        self._api = RestClient(
            name="Polygon",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            headers={"Authorization": f"Bearer {config.api_key.get_secret_value()}"},
            # Every capability is exactly one request, so the router's budget (5/min)
            # already paces requests; a second local gate would only double-count.
            gate=RateGate(()),
        )

    async def _results(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return parse.results(await self._api.get_json(path, params))

    @staticmethod
    def _symbol(symbol: str) -> str:
        # Polygon writes share classes with a dot (BRK.B).
        return symbol.strip().upper().replace("-", ".")

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            body = await self._api.get_json("v3/reference/tickers/AAPL")
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not isinstance(body, dict) or not isinstance(body.get("results"), dict):
            return Health(ok=False, message="Unexpected response from Polygon")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Key accepted")

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        if req.adjust is Adjustment.TOTAL:
            raise NotFoundError("Polygon has no total-return (dividend-adjusted) series")
        rows = await self._results(
            f"v2/aggs/ticker/{symbol}/range/1/day/{req.start.isoformat()}/{req.end.isoformat()}",
            {
                "adjusted": "true" if req.adjust is Adjustment.SPLIT else "false",
                "sort": "asc",
                "limit": 50000,
            },
        )
        bars = parse.daily_bars(rows)
        if not bars:
            raise NotFoundError(f"Polygon has no daily bars for {symbol} in this range")
        return bars

    async def corporate_splits(self, req: SymbolRangeRequest) -> list[Split]:
        rows = await self._results(
            "v3/reference/splits",
            {
                "ticker": self._symbol(req.symbol),
                "execution_date.gte": req.start.isoformat() if req.start else None,
                "execution_date.lte": req.end.isoformat() if req.end else None,
                "limit": PAGE_LIMIT,
            },
        )
        return parse.splits(rows)

    async def corporate_dividends(self, req: SymbolRangeRequest) -> list[Dividend]:
        rows = await self._results(
            "v3/reference/dividends",
            {
                "ticker": self._symbol(req.symbol),
                "ex_dividend_date.gte": req.start.isoformat() if req.start else None,
                "ex_dividend_date.lte": req.end.isoformat() if req.end else None,
                "limit": PAGE_LIMIT,
            },
        )
        return parse.dividends(rows)

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        symbol = self._symbol(req.symbol)
        body = await self._api.get_json(f"v3/reference/tickers/{symbol}")
        row = body.get("results") if isinstance(body, dict) else None
        result = parse.profile(row) if isinstance(row, dict) else None
        if result is None:
            raise NotFoundError(f"Polygon has no profile for {symbol}")
        return result

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        rows = await self._results(
            "v3/reference/tickers",
            {"search": req.query, "market": "stocks", "active": "true", "limit": req.limit},
        )
        return parse.search(rows, req.limit)

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        params: dict[str, Any] = {"order": "desc", "sort": "published_utc", "limit": req.limit}
        if len(req.symbols) == 1:
            params["ticker"] = self._symbol(req.symbols[0])
        if req.since:
            params["published_utc.gte"] = req.since.isoformat().replace("+00:00", "Z")
        items = parse.news(await self._results("v2/reference/news", params))
        if len(req.symbols) > 1:  # Polygon filters one ticker per request
            wanted = {self._symbol(s) for s in req.symbols}
            items = [i for i in items if wanted & set(i.symbols)]
        return items[: req.limit]

    # --- Options (OP-11..OP-19) ---------------------------------------------------

    async def options_expirations(self, req: OptionsRequest) -> list[date]:
        rows = await self._results(
            "v3/reference/options/contracts",
            {
                "underlying_ticker": self._symbol(req.underlying),
                "expired": "false",
                "limit": PAGE_LIMIT,
            },
        )
        seen: set[date] = set()
        for r in rows:
            exp = r.get("expiration_date")
            if isinstance(exp, str):
                with contextlib.suppress(ValueError):
                    seen.add(date.fromisoformat(exp))
        return sorted(seen)

    async def options_chain(self, req: OptionsRequest) -> list[OptionContract]:
        return await self._fetch_chain(req)

    async def options_greeks(self, req: OptionsRequest) -> list[OptionContract]:
        return await self._fetch_chain(req)

    async def _fetch_chain(self, req: OptionsRequest) -> list[OptionContract]:
        params: dict[str, Any] = {
            "underlying_asset": self._symbol(req.underlying),
            "limit": PAGE_LIMIT,
        }
        if req.expiration:
            params["expiration_date"] = req.expiration.isoformat()
        if req.option_type != "both":
            params["contract_type"] = req.option_type
        rows = await self._results("v3/snapshot/options/" + self._symbol(req.underlying), params)
        now = datetime.now(UTC)
        contracts: list[OptionContract] = []
        for r in rows:
            det = r.get("details", {}) or {}
            day = r.get("day", {}) or {}
            greeks = r.get("greeks", {}) or {}
            last_quote = r.get("last_quote", {}) or {}
            otype = det.get("contract_type", "")
            if otype not in ("call", "put"):
                continue
            exp_str = det.get("expiration_date")
            exp: date | None = None
            if exp_str:
                with contextlib.suppress(ValueError, AttributeError):
                    exp = date.fromisoformat(exp_str)
            if exp is None:
                continue
            bid = last_quote.get("bid")
            ask = last_quote.get("ask")
            mid = ((bid or 0) + (ask or 0)) / 2 if bid is not None and ask is not None else None
            contracts.append(
                OptionContract(
                    symbol=det.get("ticker", ""),
                    underlying=req.underlying.upper(),
                    expiration=exp,
                    strike=float(det.get("strike_price", 0)),
                    option_type=otype,
                    last=day.get("close"),
                    bid=bid,
                    ask=ask,
                    mid=mid,
                    volume=day.get("volume"),
                    open_interest=r.get("open_interest"),
                    iv=r.get("implied_volatility"),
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
            if req.min_oi and (contracts[-1].open_interest or 0) < req.min_oi:
                contracts.pop()
        return contracts
