# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tiingo provider (MD-1): free key, 30+ years of daily US history.

Free plan: 50 requests/hour, 1,000/day and a cap of unique symbols per month. Daily
bars carry `divCash` and `splitFactor`, so splits and dividends come from the same
request. Quotes and intraday bars come from Tiingo's IEX feed (IEX venue only). News is
a paid add-on for most accounts; a 403 there marks only `news.headlines` restricted.

Auth: `Authorization: Token <key>` header (never in the URL).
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
    Dividend,
    IntradayBarsRequest,
    NewsItem,
    NewsRequest,
    Profile,
    Quote,
    QuotesRequest,
    SearchRequest,
    SecurityRef,
    Split,
    SymbolRangeRequest,
    SymbolRequest,
)
from cerno.providers.builtin._rest import RestClient
from cerno.providers.builtin.tiingo import parse

API = "https://api.tiingo.com"
FULL_HISTORY_START = date(1990, 1, 1)
"""Range start for splits/dividends when the request leaves it open."""
RESAMPLE = {1: "1min", 5: "5min", 15: "15min", 30: "30min", 60: "1hour"}


class TiingoConfig(BaseModel):
    api_key: SecretStr  # TIINGO_API_KEY


class TiingoProvider(Provider):
    id = "tiingo"
    display_name = "Tiingo"
    homepage = "https://www.tiingo.com"
    signup_url = "https://www.tiingo.com/account/api/token"
    terms_url = "https://www.tiingo.com/about/terms"
    requires_key = True
    config_schema = TiingoConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(50, Window.HOUR), RateLimit(1000, Window.DAY))
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec(
            latency=Latency.EOD, quality=85, notes="30+ years; raw, split- or total-return adjusted"
        ),
        Capability.BARS_INTRADAY: CapabilitySpec(
            latency=Latency.DELAYED, quality=45, notes="IEX venue only"
        ),
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(
            latency=Latency.DELAYED, quality=45, notes="IEX top-of-book, many symbols per call"
        ),
        Capability.CORPORATE_SPLITS: CapabilitySpec(latency=Latency.EOD, quality=75),
        Capability.CORPORATE_DIVIDENDS: CapabilitySpec(
            latency=Latency.EOD, quality=75, notes="Ex-date and cash amount"
        ),
        Capability.REFERENCE_PROFILE: CapabilitySpec(latency=Latency.STATIC, quality=50),
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=55),
        Capability.NEWS_HEADLINES: CapabilitySpec(
            latency=Latency.DELAYED, quality=55, notes="Needs Tiingo's news add-on"
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, TiingoConfig)
        self._api = RestClient(
            name="Tiingo",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            headers={"Authorization": f"Token {config.api_key.get_secret_value()}"},
            classify=parse.classify,
        )

    async def _list(self, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        body = await self._api.get_json(path, params)
        return body if isinstance(body, list) else []

    @staticmethod
    def _symbol(symbol: str) -> str:
        # Tiingo uses dashes for share classes (BRK-B), like most vendors.
        return symbol.strip().upper().replace(".", "-")

    async def _daily(self, symbol: str, start: date, end: date) -> list[dict[str, Any]]:
        return await self._list(
            f"tiingo/daily/{symbol}/prices",
            {"startDate": start.isoformat(), "endDate": end.isoformat()},
        )

    # --- capabilities -------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            body = await self._api.get_json("api/test")
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not isinstance(body, dict) or "message" not in body:
            return Health(ok=False, message="Unexpected response from Tiingo")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Key accepted")

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        bars = parse.bars(await self._daily(symbol, req.start, req.end), req.adjust)
        if not bars:
            raise NotFoundError(f"Tiingo has no daily bars for {symbol} in this range")
        return bars

    async def bars_intraday(self, req: IntradayBarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        rows = await self._list(
            f"iex/{symbol}/prices",
            {
                "startDate": req.start.astimezone(UTC).date().isoformat(),
                "endDate": req.end.astimezone(UTC).date().isoformat(),
                "resampleFreq": RESAMPLE[req.interval_minutes],
                "columns": "open,high,low,close,volume",
            },
        )
        bars = [b for b in parse.intraday(rows) if req.start <= b.ts <= req.end]
        if not bars:
            raise NotFoundError(f"Tiingo has no intraday bars for {symbol} in this range")
        return bars

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        symbols = list(dict.fromkeys(self._symbol(s) for s in req.symbols))
        quotes = []
        for start in range(0, len(symbols), 100):  # one request per 100 tickers
            rows = await self._list("iex", {"tickers": ",".join(symbols[start : start + 100])})
            quotes += [q for row in rows if (q := parse.quote(row)) is not None]
        if not quotes:
            raise NotFoundError("Tiingo has no quotes for these symbols")
        return quotes

    def _range(self, req: SymbolRangeRequest) -> tuple[date, date]:
        today = self.ctx.clock.now().date()
        return req.start or FULL_HISTORY_START, req.end or today

    async def corporate_splits(self, req: SymbolRangeRequest) -> list[Split]:
        start, end = self._range(req)
        return parse.splits(await self._daily(self._symbol(req.symbol), start, end))

    async def corporate_dividends(self, req: SymbolRangeRequest) -> list[Dividend]:
        start, end = self._range(req)
        return parse.dividends(await self._daily(self._symbol(req.symbol), start, end))

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        symbol = self._symbol(req.symbol)
        body = await self._api.get_json(f"tiingo/daily/{symbol}")
        result = parse.profile(body) if isinstance(body, dict) else None
        if result is None:
            raise NotFoundError(f"Tiingo has no profile for {symbol}")
        return result

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        rows = await self._list("tiingo/utilities/search", {"query": req.query, "limit": 50})
        return parse.search(rows, req.limit)

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        params: dict[str, Any] = {"limit": req.limit}
        if req.symbols:
            params["tickers"] = ",".join(self._symbol(s).lower() for s in req.symbols)
        if req.since:
            params["startDate"] = req.since.astimezone(UTC).date().isoformat()
        items = parse.news(await self._list("tiingo/news", params))
        if req.since:
            items = [i for i in items if i.published_at >= req.since]
        return items[: req.limit]
