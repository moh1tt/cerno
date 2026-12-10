# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alpha Vantage provider (MD-1): free key, 25 requests/day.

The free plan covers unadjusted daily bars (last 100 sessions; full history and
adjusted series are premium), annual and quarterly statements, company overview,
symbol search, news with sentiment scores and latest-price quotes (GLOBAL_QUOTE).
With 25 calls a day it is a fallback: the router prefers other providers, and every
response is cached.

Auth: `apikey` query parameter (the only option); `_rest` redacts it from logs.
"""

from __future__ import annotations

import time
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
    Window,
)
from cerno.plugin_sdk.schemas import (
    Adjustment,
    Bar,
    BarsRequest,
    FundamentalFact,
    FundamentalsRequest,
    NewsItem,
    NewsRequest,
    PeriodType,
    Profile,
    Quote,
    QuotesRequest,
    SearchRequest,
    SecurityRef,
    SymbolRequest,
)
from cerno.providers.builtin._rest import RateGate, RestClient
from cerno.providers.builtin.alphavantage import parse

API = "https://www.alphavantage.co"
COMPACT_SESSIONS = timedelta(days=140)
"""`outputsize=compact` returns the last 100 sessions (~140 calendar days)."""
MAX_QUOTE_SYMBOLS = 5
"""Symbols one quotes call fetches individually; the free plan has only 25 requests a day."""


class AlphaVantageConfig(BaseModel):
    api_key: SecretStr  # ALPHAVANTAGE_API_KEY


class AlphaVantageProvider(Provider):
    id = "alphavantage"
    display_name = "Alpha Vantage"
    homepage = "https://www.alphavantage.co"
    signup_url = "https://www.alphavantage.co/support/#api-key"
    terms_url = "https://www.alphavantage.co/terms_of_service/"
    requires_key = True
    config_schema = AlphaVantageConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(25, Window.DAY),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.FUNDAMENTALS_STATEMENTS: CapabilitySpec(
            latency=Latency.STATIC,
            quality=60,
            cost=3,
            notes="Annual and quarterly; filing date estimated from SEC deadlines",
        ),
        Capability.NEWS_HEADLINES: CapabilitySpec(
            latency=Latency.DELAYED, quality=55, notes="Includes per-ticker sentiment scores"
        ),
        Capability.BARS_DAILY: CapabilitySpec(
            latency=Latency.EOD, quality=35, notes="Unadjusted, last 100 sessions on the free plan"
        ),
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=45,
            notes="One request per symbol; stamped with the latest trading day",
        ),
        Capability.REFERENCE_PROFILE: CapabilitySpec(latency=Latency.STATIC, quality=55),
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=50),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, AlphaVantageConfig)
        self._api = RestClient(
            name="Alpha Vantage",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            params={"apikey": config.api_key.get_secret_value()},
            # Alpha Vantage asks free users to stay near 1 request/second; the daily cap
            # is the router budget's job.
            gate=RateGate((RateLimit(1, Window.SECOND),)),
        )

    async def _query(self, function: str, **params: Any) -> dict[str, Any]:
        body = parse.check(await self._api.get_json("query", {"function": function, **params}))
        return body if isinstance(body, dict) else {}

    @staticmethod
    def _symbol(symbol: str) -> str:
        return symbol.strip().upper().replace("-", ".")

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            body = await self._query("SYMBOL_SEARCH", keywords="AAPL")
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if "bestMatches" not in body:
            return Health(ok=False, message="Unexpected response from Alpha Vantage")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Key accepted")

    async def fundamentals_statements(self, req: FundamentalsRequest) -> list[FundamentalFact]:
        symbol = self._symbol(req.symbol)
        if req.period is PeriodType.TTM:
            raise NotFoundError("Alpha Vantage statements are annual or quarterly, not TTM")
        facts: list[FundamentalFact] = []
        if req.period is not PeriodType.INSTANT:
            for function, items in (("INCOME_STATEMENT", parse.INCOME),
                                    ("CASH_FLOW", parse.CASH_FLOW)):  # fmt: skip
                body = await self._query(function, symbol=symbol)
                facts += parse.statement_facts(body, items, period=req.period, instant=False)
        if req.period in (None, PeriodType.INSTANT):
            body = await self._query("BALANCE_SHEET", symbol=symbol)
            facts += parse.statement_facts(body, parse.BALANCE, period=req.period, instant=True)
        if req.concepts:
            wanted = set(req.concepts)
            facts = [f for f in facts if f.concept in wanted]
        if not facts:
            raise NotFoundError(f"Alpha Vantage has no statements for {symbol}")
        return facts

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        if req.adjust is not Adjustment.RAW:
            raise NotFoundError("Alpha Vantage's free daily series is unadjusted only")
        recent = req.start >= self.ctx.clock.now().date() - COMPACT_SESSIONS
        body = await self._query(
            "TIME_SERIES_DAILY", symbol=symbol, outputsize="compact" if recent else "full"
        )
        bars = [b for b in parse.daily_bars(body) if req.start <= b.ts.date() <= req.end]
        if not bars:
            raise NotFoundError(f"Alpha Vantage has no daily bars for {symbol} in this range")
        return bars

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        symbols = list(dict.fromkeys(self._symbol(s) for s in req.symbols))
        out: list[Quote] = []
        for symbol in symbols[:MAX_QUOTE_SYMBOLS]:
            quote = parse.quote(await self._query("GLOBAL_QUOTE", symbol=symbol))
            if quote is not None:
                out.append(quote)
        if not out:
            raise NotFoundError("Alpha Vantage has no quotes for these symbols")
        return out

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        symbol = self._symbol(req.symbol)
        result = parse.profile(await self._query("OVERVIEW", symbol=symbol))
        if result is None:
            raise NotFoundError(f"Alpha Vantage has no profile for {symbol}")
        return result

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        return parse.search(await self._query("SYMBOL_SEARCH", keywords=req.query), req.limit)

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        symbols = [self._symbol(s) for s in req.symbols]
        params: dict[str, Any] = {"limit": max(50, req.limit), "sort": "LATEST"}
        if symbols:
            params["tickers"] = ",".join(symbols)
        if req.since:  # one day early: the feed's time zone is undocumented (see parse.news)
            params["time_from"] = (req.since - timedelta(days=1)).strftime("%Y%m%dT%H%M")
        body = await self._query("NEWS_SENTIMENT", **params)
        items = parse.news(body, symbols[0] if len(symbols) == 1 else None)
        if req.since:
            items = [i for i in items if i.published_at >= req.since]
        return items[: req.limit]
