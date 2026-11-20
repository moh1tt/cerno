# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finnhub provider (MD-1): free key, ~60 calls/min, real-time US trades over WebSocket.

Free-tier coverage as of late 2026: quotes, trade stream (≤ 50 symbols), search,
profiles, company/market news, earnings calendar and surprises, insider transactions.
Candles (daily/intraday bars), estimates, splits and dividends need a paid plan, so
they're not declared; the router sends those capabilities to other providers.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from datetime import timedelta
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
    WebSocketClosedError,
    Window,
)
from cerno.plugin_sdk.schemas import (
    DateRangeRequest,
    EarningsEvent,
    EarningsSurprise,
    InsiderTransaction,
    NewsItem,
    NewsRequest,
    Profile,
    Quote,
    QuotesRequest,
    SearchRequest,
    SecurityRef,
    StreamRequest,
    SymbolRequest,
)
from cerno.providers.builtin._rest import RestClient
from cerno.providers.builtin.finnhub import parse

API = "https://finnhub.io/api/v1"
WS_URL = "wss://ws.finnhub.io"
MAX_WS_SYMBOLS = 50
MAX_FANOUT = 10
"""Most symbols one quotes/news call will fetch individually (one request each)."""
NEWS_LOOKBACK = timedelta(days=7)


class FinnhubConfig(BaseModel):
    api_key: SecretStr  # FINNHUB_API_KEY


class FinnhubProvider(Provider):
    id = "finnhub"
    display_name = "Finnhub"
    homepage = "https://finnhub.io"
    signup_url = "https://finnhub.io/register"
    terms_url = "https://finnhub.io/terms-of-service"
    requires_key = True
    config_schema = FinnhubConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(30, Window.SECOND), RateLimit(60, Window.MINUTE))
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(
            latency=Latency.REALTIME, quality=70, notes="One request per symbol"
        ),
        Capability.QUOTES_STREAM: CapabilitySpec(
            latency=Latency.REALTIME,
            quality=75,
            max_ws_symbols=MAX_WS_SYMBOLS,
            notes="Last-trade stream, US equities",
        ),
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=60),
        Capability.REFERENCE_PROFILE: CapabilitySpec(latency=Latency.STATIC, quality=65),
        Capability.NEWS_HEADLINES: CapabilitySpec(
            latency=Latency.DELAYED, quality=70, notes="Company news (last 7 days) and market news"
        ),
        Capability.CALENDAR_EARNINGS: CapabilitySpec(latency=Latency.EOD, quality=75),
        Capability.ESTIMATES_SURPRISES: CapabilitySpec(
            latency=Latency.EOD, quality=60, notes="Last 4 quarters, EPS only"
        ),
        Capability.OWNERSHIP_INSIDERS: CapabilitySpec(
            latency=Latency.EOD, quality=60, notes="Form 4 summary; SEC EDGAR is the primary source"
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, FinnhubConfig)
        self._key = config.api_key.get_secret_value()
        self._api = RestClient(
            name="Finnhub",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            headers={"X-Finnhub-Token": self._key},
        )

    @staticmethod
    def _symbol(symbol: str) -> str:
        return symbol.strip().upper()

    # --- capabilities -------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            await self._api.get_json("quote", {"symbol": "AAPL"})
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Key accepted")

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        out: list[Quote] = []
        for symbol in [self._symbol(s) for s in req.symbols][:MAX_FANOUT]:
            q = parse.quote(symbol, await self._api.get_json("quote", {"symbol": symbol}))
            if q is not None:
                out.append(q)
        if not out:
            raise NotFoundError("Finnhub has no quotes for these symbols")
        return out

    async def quotes_stream(self, req: StreamRequest) -> AsyncIterator[Quote]:
        symbols = list(dict.fromkeys(self._symbol(s) for s in req.symbols))[:MAX_WS_SYMBOLS]
        try:
            async with self.ctx.ws_connect(f"{WS_URL}?token={self._key}") as ws:
                for symbol in symbols:
                    await ws.send(json.dumps({"type": "subscribe", "symbol": symbol}))
                while True:
                    for q in parse.stream_frame(await ws.recv()):
                        yield q
        except ProviderError:
            raise
        except WebSocketClosedError as exc:
            raise ProviderError(f"Finnhub stream closed ({exc})") from None
        except Exception as exc:
            # Never chain: connection errors can carry the URL, which holds the key.
            raise ProviderError(f"Finnhub stream failed ({type(exc).__name__})") from None

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        body = await self._api.get_json("search", {"q": req.query, "exchange": "US"})
        return parse.search(body, req.limit)

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        symbol = self._symbol(req.symbol)
        result = parse.profile(
            symbol, await self._api.get_json("stock/profile2", {"symbol": symbol})
        )
        if result is None:
            raise NotFoundError(f"Finnhub has no profile for {symbol}")
        return result

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        items: list[NewsItem] = []
        if not req.symbols:
            items = parse.news(await self._api.get_json("news", {"category": "general"}))
        else:
            today = self.ctx.clock.now().date()
            start = req.since.date() if req.since else today - NEWS_LOOKBACK
            for symbol in [self._symbol(s) for s in req.symbols][:MAX_FANOUT]:
                rows = await self._api.get_json(
                    "company-news",
                    {"symbol": symbol, "from": start.isoformat(), "to": today.isoformat()},
                )
                items.extend(parse.news(rows, symbol))
        if req.since:
            items = [i for i in items if i.published_at >= req.since]
        unique = {i.id: i for i in items}.values()
        return sorted(unique, key=lambda i: i.published_at, reverse=True)[: req.limit]

    async def calendar_earnings(self, req: DateRangeRequest) -> list[EarningsEvent]:
        params: dict[str, Any] = {"from": req.start.isoformat(), "to": req.end.isoformat()}
        if not req.symbols:
            return parse.earnings_calendar(await self._api.get_json("calendar/earnings", params))
        events: list[EarningsEvent] = []
        for symbol in [self._symbol(s) for s in req.symbols][:MAX_FANOUT]:
            body = await self._api.get_json("calendar/earnings", {**params, "symbol": symbol})
            events.extend(parse.earnings_calendar(body))
        return events

    async def estimates_surprises(self, req: SymbolRequest) -> list[EarningsSurprise]:
        symbol = self._symbol(req.symbol)
        rows = await self._api.get_json("stock/earnings", {"symbol": symbol})
        result = parse.surprises(rows if isinstance(rows, list) else [])
        if not result:
            raise NotFoundError(f"Finnhub has no earnings history for {symbol}")
        return result

    async def ownership_insiders(self, req: SymbolRequest) -> list[InsiderTransaction]:
        symbol = self._symbol(req.symbol)
        body = await self._api.get_json("stock/insider-transactions", {"symbol": symbol})
        return parse.insiders(body)
