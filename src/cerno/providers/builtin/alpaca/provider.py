# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alpaca Market Data provider (MD-1): free account, 200 calls/min.

Free ("Basic") plan, as of late 2026:
- Real-time quotes and trade stream from the IEX venue only (≤ 30 stream symbols).
- Consolidated (SIP) history older than 15 minutes, so bars use SIP with the end
  clamped to 16 minutes ago; that gives full-market volume instead of IEX's slice.
- Benzinga news, corporate actions, and the asset list (via the trading API).

Paper-account keys (prefix `PK`) use the paper trading host; live keys (`AK`) the live one.
Cerno never places orders: only market data and the read-only asset list are used.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field, SecretStr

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
    WebSocketClosedError,
    Window,
)
from cerno.plugin_sdk.schemas import (
    Adjustment,
    Bar,
    BarsRequest,
    Dividend,
    IntradayBarsRequest,
    NewsItem,
    NewsRequest,
    Quote,
    QuotesRequest,
    SearchRequest,
    SecurityRef,
    Split,
    StreamRequest,
    SymbolRangeRequest,
    UniverseRequest,
)
from cerno.providers.builtin._rest import RateGate, RestClient
from cerno.providers.builtin.alpaca import parse

DATA = "https://data.alpaca.markets"
TRADING_PAPER = "https://paper-api.alpaca.markets"
TRADING_LIVE = "https://api.alpaca.markets"
STREAM = "wss://stream.data.alpaca.markets/v2"
SIP_DELAY = timedelta(minutes=16)
MAX_STREAM_SYMBOLS = {"iex": 30, "sip": 1000}
MAX_PAGES = 5
NEWS_PAGE = 50
ASSETS_TTL = timedelta(hours=12)
ADJUSTMENT = {Adjustment.RAW: "raw", Adjustment.SPLIT: "split", Adjustment.TOTAL: "all"}
TIMEFRAME = {1: "1Min", 5: "5Min", 15: "15Min", 30: "30Min", 60: "1Hour"}


class AlpacaConfig(BaseModel):
    api_key_id: SecretStr  # ALPACA_API_KEY_ID
    api_secret_key: SecretStr  # ALPACA_API_SECRET_KEY
    feed: Literal["iex", "sip"] = Field(
        default="iex", description='Quote feed: "iex" (free) or "sip" (paid Algo Trader Plus).'
    )


def _rfc3339(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class AlpacaProvider(Provider):
    id = "alpaca"
    display_name = "Alpaca"
    homepage = "https://alpaca.markets/data"
    signup_url = "https://app.alpaca.markets/signup"
    terms_url = "https://alpaca.markets/disclosures"
    requires_key = True
    config_schema = AlpacaConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(200, Window.MINUTE),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.QUOTES_SNAPSHOT: CapabilitySpec(
            latency=Latency.REALTIME, quality=70, notes="IEX venue on the free plan; batched"
        ),
        Capability.QUOTES_STREAM: CapabilitySpec(
            latency=Latency.REALTIME,
            quality=70,
            max_ws_symbols=MAX_STREAM_SYMBOLS["iex"],
            notes="IEX trades and quotes on the free plan",
        ),
        Capability.BARS_DAILY: CapabilitySpec(
            latency=Latency.EOD, quality=80, notes="Consolidated (SIP) history since 2016"
        ),
        Capability.BARS_INTRADAY: CapabilitySpec(
            latency=Latency.DELAYED, quality=80, notes="SIP bars, 15-minute delay on the free plan"
        ),
        Capability.NEWS_HEADLINES: CapabilitySpec(
            latency=Latency.DELAYED, quality=75, notes="Benzinga newswire"
        ),
        Capability.REFERENCE_UNIVERSE: CapabilitySpec(latency=Latency.STATIC, quality=75),
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=55),
        Capability.CORPORATE_SPLITS: CapabilitySpec(latency=Latency.EOD, quality=70),
        Capability.CORPORATE_DIVIDENDS: CapabilitySpec(latency=Latency.EOD, quality=70),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, AlpacaConfig)
        self._key_id = config.api_key_id.get_secret_value()
        self._secret = config.api_secret_key.get_secret_value()
        self._feed = config.feed
        headers = {"APCA-API-KEY-ID": self._key_id, "APCA-API-SECRET-KEY": self._secret}
        gate = RateGate(self.rate_limits)  # one budget for both hosts
        self._data = RestClient(
            name="Alpaca", base_url=DATA, ctx=ctx, limits=(), headers=headers, gate=gate
        )
        trading = TRADING_PAPER if self._key_id.startswith("PK") else TRADING_LIVE
        self._trading = RestClient(
            name="Alpaca", base_url=trading, ctx=ctx, limits=(), headers=headers, gate=gate
        )
        self._assets: tuple[datetime, list[SecurityRef]] | None = None

    @staticmethod
    def _symbol(symbol: str) -> str:
        return symbol.strip().upper()

    def _sip_end(self, end: datetime) -> datetime:
        return min(end, self.ctx.clock.now() - SIP_DELAY)

    async def _paged(self, path: str, params: dict[str, Any], key: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        token: str | None = None
        for _ in range(MAX_PAGES):
            body = await self._data.get_json(path, {**params, "page_token": token})
            rows.extend(body.get(key) or [])
            token = body.get("next_page_token")
            if not token:
                break
        return rows

    # --- capabilities -------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        """Checks the keys and detects the plan: SIP access on recent data means a paid plan."""
        started = time.perf_counter()
        account = "paper" if self._key_id.startswith("PK") else "live"
        try:
            await self._data.get_json("v2/stocks/snapshots", {"symbols": "AAPL", "feed": "sip"})
            plan = "Algo Trader Plus (SIP)"
        except AuthError as exc:
            if "rejected" in str(exc):
                return Health(ok=False, message=str(exc))
            try:
                await self._data.get_json("v2/stocks/snapshots", {"symbols": "AAPL", "feed": "iex"})
            except ProviderError as inner:
                return Health(ok=False, message=str(inner))
            plan = "Basic (IEX)"
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        latency = (time.perf_counter() - started) * 1000
        note = "" if plan.startswith("Basic") or self._feed == "sip" else "; set ALPACA_FEED=sip"
        return Health(
            ok=True, latency_ms=round(latency, 1), plan=plan, message=f"{account} keys{note}"
        )

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        symbols = list(dict.fromkeys(self._symbol(s) for s in req.symbols))
        body = await self._data.get_json(
            "v2/stocks/snapshots", {"symbols": ",".join(symbols), "feed": self._feed}
        )
        out = [
            q
            for s in symbols
            if isinstance(body.get(s), dict)
            and (q := parse.snapshot(s, body[s], iex=self._feed == "iex")) is not None
        ]
        if not out:
            raise NotFoundError("Alpaca has no quotes for these symbols")
        return out

    async def quotes_stream(self, req: StreamRequest) -> AsyncIterator[Quote]:
        limit = MAX_STREAM_SYMBOLS[self._feed]
        symbols = list(dict.fromkeys(self._symbol(s) for s in req.symbols))[:limit]
        state = parse.StreamState(iex=self._feed == "iex")
        try:
            async with self.ctx.ws_connect(f"{STREAM}/{self._feed}") as ws:
                await ws.send(
                    json.dumps({"action": "auth", "key": self._key_id, "secret": self._secret})
                )
                subscribed = False
                while True:
                    quotes = state.handle(json.loads(await ws.recv()))
                    if state.authenticated and not subscribed:
                        message = {"action": "subscribe", "trades": symbols, "quotes": symbols}
                        await ws.send(json.dumps(message))
                        subscribed = True
                    for q in quotes:
                        yield q
        except ProviderError:
            raise
        except WebSocketClosedError as exc:
            raise ProviderError(f"Alpaca stream closed ({exc})") from None
        except Exception as exc:
            raise ProviderError(f"Alpaca stream failed ({type(exc).__name__})") from None

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        start = datetime.combine(req.start, datetime.min.time(), UTC)
        end = self._sip_end(datetime.combine(req.end, datetime.max.time(), UTC))
        rows = await self._paged(
            f"v2/stocks/{symbol}/bars",
            {"timeframe": "1Day", "start": _rfc3339(start), "end": _rfc3339(end),
             "adjustment": ADJUSTMENT[req.adjust], "feed": "sip", "limit": 10000},
            "bars",
        )  # fmt: skip
        if not rows:
            raise NotFoundError(f"Alpaca has no daily bars for {symbol} in this range")
        return parse.bars(rows, daily=True, total_return=req.adjust is Adjustment.TOTAL)

    async def bars_intraday(self, req: IntradayBarsRequest) -> list[Bar]:
        symbol = self._symbol(req.symbol)
        end = self._sip_end(req.end)
        if end <= req.start:
            raise NotFoundError("the free plan's SIP data is 15 minutes behind")
        rows = await self._paged(
            f"v2/stocks/{symbol}/bars",
            {"timeframe": TIMEFRAME[req.interval_minutes], "start": _rfc3339(req.start),
             "end": _rfc3339(end), "adjustment": "split", "feed": "sip", "limit": 10000},
            "bars",
        )  # fmt: skip
        return parse.bars(rows, daily=False, total_return=False)

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        params: dict[str, Any] = {"limit": min(req.limit, NEWS_PAGE), "sort": "desc"}
        if req.symbols:
            params["symbols"] = ",".join(self._symbol(s) for s in req.symbols)
        if req.since:
            params["start"] = _rfc3339(req.since)
        rows: list[dict[str, Any]] = []
        token: str | None = None
        while len(rows) < req.limit:
            body = await self._data.get_json("v1beta1/news", {**params, "page_token": token})
            rows.extend(body.get("news") or [])
            token = body.get("next_page_token")
            if not token:
                break
        return parse.news(rows)[: req.limit]

    async def _asset_list(self) -> list[SecurityRef]:
        now = self.ctx.clock.now()
        if self._assets is None or now - self._assets[0] > ASSETS_TTL:
            rows = await self._trading.get_json(
                "v2/assets", {"status": "active", "asset_class": "us_equity"}
            )
            self._assets = (now, parse.assets(rows if isinstance(rows, list) else []))
        return self._assets[1]

    async def reference_universe(self, req: UniverseRequest) -> list[SecurityRef]:
        # Alpaca doesn't type assets (common vs ETF), so a type filter can't be honoured.
        if req.security_types:
            raise NotFoundError("Alpaca's asset list has no security types")
        return await self._asset_list()

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        return parse.search(await self._asset_list(), req.query, req.limit)

    async def _corporate_actions(self, req: SymbolRangeRequest, types: str) -> dict[str, Any]:
        today = self.ctx.clock.now().date()
        params = {
            "symbols": self._symbol(req.symbol),
            "types": types,
            "start": (req.start or today - timedelta(days=365 * 5)).isoformat(),
            "end": (req.end or today).isoformat(),
            "limit": 1000,
        }
        body: dict[str, Any] = await self._data.get_json("v1beta1/corporate-actions", params)
        return body

    async def corporate_splits(self, req: SymbolRangeRequest) -> list[Split]:
        body = await self._corporate_actions(req, "forward_split,reverse_split")
        return parse.splits(body, self._symbol(req.symbol))

    async def corporate_dividends(self, req: SymbolRangeRequest) -> list[Dividend]:
        body = await self._corporate_actions(req, "cash_dividend")
        return parse.dividends(body, self._symbol(req.symbol))
