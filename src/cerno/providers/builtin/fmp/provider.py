# SPDX-License-Identifier: AGPL-3.0-or-later
"""Financial Modeling Prep provider (MD-1): free key, ~250 calls/day.

Uses FMP's current `/stable` API. The free plan covers US stocks with about five years
of daily history and annual statements; quarterly statements and some endpoints need a
paid plan. Those return HTTP 402, which the router records as plan-restricted for that
capability only, so the rest of FMP keeps working.

FMP accepts the key only as an `apikey` query parameter; `_rest` redacts it from logs.
"""

from __future__ import annotations

import time
from datetime import date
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
    DateRangeRequest,
    Dividend,
    EarningsEvent,
    EstimateConsensus,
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
    Split,
    SymbolRangeRequest,
    SymbolRequest,
)
from cerno.providers.builtin._rest import RestClient
from cerno.providers.builtin.fmp import parse

API = "https://financialmodelingprep.com/stable"
STATEMENT_LIMIT = 5
MAX_FANOUT = 5
"""Symbols one quotes call fetches individually; FMP's daily budget is small."""
BARS_PATH = {
    Adjustment.RAW: "historical-price-eod/non-split-adjusted",
    Adjustment.SPLIT: "historical-price-eod/full",
    Adjustment.TOTAL: "historical-price-eod/dividend-adjusted",
}


class FmpConfig(BaseModel):
    api_key: SecretStr  # FMP_API_KEY


class FmpProvider(Provider):
    id = "fmp"
    display_name = "Financial Modeling Prep"
    homepage = "https://site.financialmodelingprep.com"
    signup_url = "https://site.financialmodelingprep.com/register"
    terms_url = "https://site.financialmodelingprep.com/terms-of-service"
    requires_key = True
    config_schema = FmpConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(250, Window.DAY), RateLimit(300, Window.MINUTE))
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.FUNDAMENTALS_STATEMENTS: CapabilitySpec(
            latency=Latency.STATIC,
            quality=75,
            cost=3,
            notes="Standardized statements, 5 years annual on the free plan",
        ),
        Capability.REFERENCE_PROFILE: CapabilitySpec(
            latency=Latency.STATIC, quality=80, notes="Sector, industry, description, employees"
        ),
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=65),
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(
            latency=Latency.DELAYED, quality=50, notes="One call per symbol"
        ),
        Capability.BARS_DAILY: CapabilitySpec(
            latency=Latency.EOD, quality=70, notes="About 5 years on the free plan"
        ),
        Capability.NEWS_HEADLINES: CapabilitySpec(latency=Latency.DELAYED, quality=60),
        Capability.CALENDAR_EARNINGS: CapabilitySpec(latency=Latency.EOD, quality=65),
        Capability.ESTIMATES_CONSENSUS: CapabilitySpec(
            latency=Latency.EOD, quality=70, notes="Annual EPS, revenue and EBITDA"
        ),
        Capability.CORPORATE_SPLITS: CapabilitySpec(latency=Latency.EOD, quality=70),
        Capability.CORPORATE_DIVIDENDS: CapabilitySpec(latency=Latency.EOD, quality=70),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, FmpConfig)
        self._api = RestClient(
            name="FMP",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            params={"apikey": config.api_key.get_secret_value()},
        )

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        return parse.check(await self._api.get_json(path, params))

    async def _list(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        body = await self._get(path, params)
        return body if isinstance(body, list) else []

    @staticmethod
    def _symbol(symbol: str) -> str:
        return symbol.strip().upper()

    # --- capabilities -------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            rows = await self._list("profile", {"symbol": "AAPL"})
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not rows:
            return Health(ok=False, message="FMP returned no data for a known symbol")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Key accepted")

    async def fundamentals_statements(self, req: FundamentalsRequest) -> list[FundamentalFact]:
        symbol = self._symbol(req.symbol)
        if req.period is PeriodType.TTM:
            raise NotFoundError("FMP statements are annual or quarterly, not TTM")
        fmp_period = "quarter" if req.period is PeriodType.QUARTERLY else "annual"
        params = {"symbol": symbol, "period": fmp_period, "limit": STATEMENT_LIMIT}
        flows = req.period is not PeriodType.INSTANT
        stocks = req.period in (None, PeriodType.INSTANT)
        facts: list[FundamentalFact] = []
        if flows:
            rows = await self._list("income-statement", params)
            facts += parse.statement_facts(rows, parse.INCOME, instant=False)
            rows = await self._list("cash-flow-statement", params)
            facts += parse.statement_facts(rows, parse.CASH_FLOW, instant=False)
        if stocks:
            rows = await self._list("balance-sheet-statement", params)
            facts += parse.statement_facts(rows, parse.BALANCE, instant=True)
        if req.concepts:
            wanted = set(req.concepts)
            facts = [f for f in facts if f.concept in wanted]
        if not facts:
            raise NotFoundError(f"FMP has no statements for {symbol}")
        return facts

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        symbol = self._symbol(req.symbol)
        result = parse.profile(await self._list("profile", {"symbol": symbol}))
        if result is None:
            raise NotFoundError(f"FMP has no profile for {symbol}")
        return result

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        rows = await self._list("search-symbol", {"query": req.query, "limit": 50})
        return parse.search(rows, req.limit)

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        out: list[Quote] = []
        for symbol in list(dict.fromkeys(self._symbol(s) for s in req.symbols))[:MAX_FANOUT]:
            q = parse.quote(await self._list("quote", {"symbol": symbol}))
            if q is not None:
                out.append(q)
        if not out:
            raise NotFoundError("FMP has no quotes for these symbols")
        return out

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        rows = await self._list(
            BARS_PATH[req.adjust],
            {"symbol": symbol, "from": req.start.isoformat(), "to": req.end.isoformat()},
        )
        bars = parse.bars(rows, adjusted=req.adjust is Adjustment.TOTAL)
        if not bars:
            raise NotFoundError(f"FMP has no daily bars for {symbol} in this range")
        return bars

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        if req.symbols:
            symbols = ",".join(self._symbol(s) for s in req.symbols)
            rows = await self._list("news/stock", {"symbols": symbols, "limit": req.limit})
        else:
            rows = await self._list("news/general-latest", {"page": 0, "limit": req.limit})
        items = parse.news(rows)
        if req.since:
            items = [i for i in items if i.published_at >= req.since]
        return items[: req.limit]

    async def calendar_earnings(self, req: DateRangeRequest) -> list[EarningsEvent]:
        rows = await self._list(
            "earnings-calendar", {"from": req.start.isoformat(), "to": req.end.isoformat()}
        )
        events = parse.earnings(rows)
        if req.symbols:
            wanted = {self._symbol(s) for s in req.symbols}
            events = [e for e in events if e.symbol in wanted]
        return events

    async def estimates_consensus(self, req: SymbolRequest) -> list[EstimateConsensus]:
        symbol = self._symbol(req.symbol)
        rows = await self._list(
            "analyst-estimates", {"symbol": symbol, "period": "annual", "limit": 10}
        )
        result = parse.estimates(rows, as_of=self.ctx.clock.now().date())
        if not result:
            raise NotFoundError(f"FMP has no estimates for {symbol}")
        return result

    def _in_range(self, day: date, req: SymbolRangeRequest) -> bool:
        return (req.start is None or day >= req.start) and (req.end is None or day <= req.end)

    async def corporate_splits(self, req: SymbolRangeRequest) -> list[Split]:
        rows = await self._list("splits", {"symbol": self._symbol(req.symbol)})
        return [s for s in parse.splits(rows) if self._in_range(s.ex_date, req)]

    async def corporate_dividends(self, req: SymbolRangeRequest) -> list[Dividend]:
        rows = await self._list("dividends", {"symbol": self._symbol(req.symbol)})
        return [d for d in parse.dividends(rows) if self._in_range(d.ex_date, req)]
