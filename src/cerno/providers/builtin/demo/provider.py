# SPDX-License-Identifier: AGPL-3.0-or-later
"""Demo provider (MD-1, MD-25): always on, offline, no key.

Serves the bundled dataset: SEC fundamentals and filings for 50 tickers, simulated
daily prices shifted so the last session is "yesterday", a looping intraday replay,
and synthetic estimates. Quality is low on purpose: any real provider wins the route.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    NotFoundError,
    Provider,
    ProviderContext,
)
from cerno.plugin_sdk.schemas import (
    Bar,
    BarsRequest,
    DateRangeRequest,
    EarningsEvent,
    EarningsSurprise,
    EstimateConsensus,
    Filing,
    FilingsRequest,
    FundamentalFact,
    FundamentalsRequest,
    IntradayBarsRequest,
    NewsItem,
    NewsRequest,
    OptionContract,
    OptionsRequest,
    Profile,
    Quote,
    QuotesRequest,
    SearchRequest,
    SecurityRef,
    SharesOutstanding,
    StreamRequest,
    SymbolRequest,
    UniverseRequest,
)
from cerno.providers.builtin.demo import replay
from cerno.providers.builtin.demo.news import DemoNews, load_news
from cerno.providers.builtin.demo.store import Row, default_data_dir, group_by_symbol, read_table
from cerno.providers.builtin.demo.synth import Ohlcv
from cerno.providers.builtin.demo.universe import ETFS
from cerno.providers.builtin.sec_edgar import parse as sec_parse

QUARTER = timedelta(days=91)


class DemoConfig(BaseModel):
    data_dir: Path | None = Field(
        default=None, description="Override the bundled dataset (DEMO_DATA_DIR)."
    )
    tick_interval: float = Field(
        default=1.0, gt=0, le=60, description="Seconds between replay ticks."
    )


def _spec(latency: Latency = Latency.STATIC, notes: str = "Demo dataset") -> CapabilitySpec:
    return CapabilitySpec(latency=latency, quality=5, coverage="50 demo tickers", notes=notes)


def _ohlcv(row: Row) -> Ohlcv:
    return Ohlcv(row["open"], row["high"], row["low"], row["close"], row["volume"])


class DemoData:
    """Lazily loaded, in-memory view of the dataset (≈ 2 MB of parquet)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _table(self, name: str) -> dict[str, list[Row]]:
        return group_by_symbol(read_table(self.root / f"{name}.parquet"))

    @cached_property
    def manifest(self) -> dict[str, Any]:
        return dict(json.loads((self.root / "manifest.json").read_text("utf-8")))

    @cached_property
    def securities(self) -> dict[str, Row]:
        return {s: rows[0] for s, rows in self._table("securities").items()}

    @cached_property
    def facts(self) -> dict[str, list[Row]]:
        return self._table("facts")

    @cached_property
    def shares(self) -> dict[str, list[Row]]:
        return self._table("shares")

    @cached_property
    def filings(self) -> dict[str, list[Row]]:
        return self._table("filings")

    @cached_property
    def daily(self) -> dict[str, list[Ohlcv]]:
        return {s: [_ohlcv(r) for r in sorted(rows, key=lambda r: r["session"])]
                for s, rows in self._table("bars_1d").items()}  # fmt: skip

    @cached_property
    def minutes(self) -> dict[str, list[Ohlcv]]:
        return {s: [_ohlcv(r) for r in sorted(rows, key=lambda r: r["minute"])]
                for s, rows in self._table("bars_1m").items()}  # fmt: skip

    @cached_property
    def estimates(self) -> dict[str, list[Row]]:
        return self._table("estimates")

    @cached_property
    def surprises(self) -> dict[str, list[Row]]:
        return self._table("surprises")

    @cached_property
    def news(self) -> list[DemoNews]:
        return sorted(load_news(self.root / "news"), key=lambda n: n.hours_ago)


class DemoProvider(Provider):
    id = "demo"
    display_name = "Demo data"
    homepage = "https://github.com/moh1tt/cerno/tree/master/data/demo"
    requires_key = False
    config_schema = DemoConfig
    version = "0.1.0"
    author = "Cerno contributors"
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.REFERENCE_SEARCH: _spec(),
        Capability.REFERENCE_PROFILE: _spec(),
        Capability.REFERENCE_UNIVERSE: _spec(),
        Capability.QUOTES_SNAPSHOT: _spec(Latency.REALTIME, "Simulated replay"),
        Capability.QUOTES_STREAM: _spec(Latency.REALTIME, "Simulated replay"),
        Capability.BARS_DAILY: _spec(Latency.EOD, "Simulated prices"),
        Capability.BARS_INTRADAY: _spec(Latency.REALTIME, "Simulated replay"),
        Capability.FUNDAMENTALS_FACTS_ASREPORTED: _spec(notes="SEC XBRL facts (public domain)"),
        Capability.FUNDAMENTALS_SHARES: _spec(notes="SEC cover-page shares"),
        Capability.ESTIMATES_CONSENSUS: _spec(notes="Synthetic estimates"),
        Capability.ESTIMATES_SURPRISES: _spec(notes="SEC actuals vs synthetic estimates"),
        Capability.CALENDAR_EARNINGS: _spec(notes="Projected from SEC filing cadence"),
        Capability.FILINGS_LIST: _spec(notes="SEC filings (public domain)"),
        Capability.NEWS_HEADLINES: _spec(Latency.DELAYED, "Handwritten sample news"),
        Capability.OPTIONS_EXPIRATIONS: _spec(Latency.STATIC, "Synthetic options"),
        Capability.OPTIONS_CHAIN: _spec(Latency.STATIC, "Synthetic options (Black-Scholes smile)"),
        Capability.OPTIONS_GREEKS: _spec(Latency.STATIC, "Synthetic greeks (Black-Scholes)"),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, DemoConfig)
        self.data = DemoData(config.data_dir or default_data_dir())
        self.tick_interval = config.tick_interval

    def _now(self) -> datetime:
        return self.ctx.clock.now()

    def _symbol(self, symbol: str) -> str:
        sym = sec_parse.normalize_symbol(symbol)
        if sym not in self.data.securities:
            raise NotFoundError(f"{symbol} is not in the demo dataset")
        return sym

    def _priced(self, symbol: str) -> str:
        """Companies and the index ETFs (prices only)."""
        sym = sec_parse.normalize_symbol(symbol)
        if sym not in self.data.daily:
            raise NotFoundError(f"{symbol} has no demo prices")
        return sym

    # --- reference ----------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        try:
            manifest = self.data.manifest
        except (OSError, ValueError) as exc:
            return Health(ok=False, message=f"demo dataset unavailable: {exc}")
        return Health(
            ok=True, latency_ms=0.0, plan="local", message=f"demo dataset v{manifest['version']}"
        )

    def _rows(self) -> list[sec_parse.TickerRow]:
        return [sec_parse.TickerRow(s, int(r["cik"]), r["name"], r["exchange"])
                for s, r in sorted(self.data.securities.items())]  # fmt: skip

    def _etf_refs(self) -> list[SecurityRef]:
        return [
            SecurityRef(symbol=e.symbol, name=e.name, security_type="etf")
            for e in ETFS
            if e.symbol in self.data.daily
        ]

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        companies = sec_parse.search_tickers(self._rows(), req.query, req.limit)
        sym = sec_parse.normalize_symbol(req.query)
        text = req.query.strip().upper()
        etfs = [r for r in self._etf_refs() if r.symbol.startswith(sym) or text in r.name.upper()]
        exact = [r for r in etfs if r.symbol == sym]
        rest = [r for r in etfs if r.symbol != sym]
        return [*exact, *companies, *rest][: req.limit]

    async def reference_universe(self, req: UniverseRequest) -> list[SecurityRef]:
        types = set(req.security_types)
        companies = [r.ref() for r in self._rows()] if not types or "common" in types else []
        # The index ETFs have prices only, but they are listed so search and charts find them.
        etfs = self._etf_refs() if not types or "etf" in types else []
        return companies + etfs

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        r = self.data.securities[self._symbol(req.symbol)]
        return Profile(
            symbol=r["symbol"], name=r["name"], cik=r["cik"], exchange=r["exchange"],
            country=r["country"], currency="USD", sic=r["sic"], sector=r["sector"],
            industry=r["industry"], website=r["website"],
        )  # fmt: skip

    # --- prices -------------------------------------------------------------------------

    def _quote(self, sym: str, now: datetime) -> Quote:
        return replay.quote_at(sym, self.data.minutes[sym], self.data.daily[sym][-1].close, now)

    async def quotes_snapshot(self, req: QuotesRequest) -> list[Quote]:
        now = self._now()
        quotes = [self._quote(s, now) for s in map(sec_parse.normalize_symbol, req.symbols)
                  if s in self.data.daily]  # fmt: skip
        if not quotes:
            raise NotFoundError("none of these symbols are in the demo dataset")
        return quotes

    async def quotes_stream(self, req: StreamRequest) -> AsyncIterator[Quote]:
        symbols = [s for s in map(sec_parse.normalize_symbol, req.symbols) if s in self.data.daily]
        if not symbols:
            raise NotFoundError("none of these symbols are in the demo dataset")
        while True:
            now = self._now()
            for sym in symbols:
                yield self._quote(sym, now)
            await asyncio.sleep(self.tick_interval)

    async def bars_daily(self, req: BarsRequest) -> list[Bar]:
        bars = self.data.daily[self._priced(req.symbol)]
        dates = replay.session_dates(len(bars), self._now())
        return [
            Bar(ts=datetime.combine(d, time(), UTC), open=b.open, high=b.high, low=b.low,
                close=b.close, volume=b.volume, adj_close=b.close)
            for d, b in zip(dates, bars, strict=True)
            if req.start <= d <= req.end
        ]  # fmt: skip

    async def bars_intraday(self, req: IntradayBarsRequest) -> list[Bar]:
        sym = self._priced(req.symbol)
        return replay.minute_bars(
            self.data.minutes[sym], self._now(), req.start, req.end, req.interval_minutes
        )

    # --- fundamentals & events ----------------------------------------------------------

    async def fundamentals_facts_asreported(
        self, req: FundamentalsRequest
    ) -> list[FundamentalFact]:
        rows = self.data.facts.get(self._symbol(req.symbol), [])
        wanted = {":".join(sec_parse.split_concept(c)) for c in req.concepts}
        fields = FundamentalFact.model_fields
        facts = [
            FundamentalFact.model_validate({k: v for k, v in r.items() if k in fields})
            for r in rows
            if (not wanted or r["concept"] in wanted)
            and (req.period is None or r["period_type"] == req.period)
        ]
        if not facts:
            raise NotFoundError(f"no demo facts for {req.symbol}")
        return facts

    async def fundamentals_shares(self, req: SymbolRequest) -> list[SharesOutstanding]:
        rows = self.data.shares.get(self._symbol(req.symbol), [])
        return [
            SharesOutstanding(as_of=r["as_of"], shares=r["shares"], filed_at=r["filed_at"])
            for r in rows
        ]

    async def filings_list(self, req: FilingsRequest) -> list[Filing]:
        rows = sorted(
            self.data.filings.get(self._symbol(req.symbol), []),
            key=lambda r: r["filed_at"],
            reverse=True,
        )
        out = [
            Filing.model_validate({k: v for k, v in r.items() if k != "symbol"})
            for r in rows
            if (not req.forms or r["form"] in req.forms)
            and (req.since is None or r["filed_at"].date() >= req.since)
        ]
        return out[: req.limit]

    async def estimates_consensus(self, req: SymbolRequest) -> list[EstimateConsensus]:
        rows = self.data.estimates.get(self._symbol(req.symbol), [])
        return [
            EstimateConsensus.model_validate({k: v for k, v in r.items() if k != "symbol"})
            for r in rows
        ]

    async def estimates_surprises(self, req: SymbolRequest) -> list[EarningsSurprise]:
        rows = self.data.surprises.get(self._symbol(req.symbol), [])
        return [
            EarningsSurprise.model_validate({k: v for k, v in r.items() if k != "symbol"})
            for r in rows
        ]

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        """Newest first. With symbols: items mentioning any of them; without: everything."""
        now = self._now()
        focus = [sec_parse.normalize_symbol(s) for s in req.symbols]
        wanted = set(focus)
        out: list[NewsItem] = []
        for news in self.data.news:
            if wanted and not wanted & news.entities.keys():
                continue
            item = news.item(now, focus)
            if req.since is not None and item.published_at < req.since:
                break  # sorted newest first
            out.append(item)
            if len(out) >= req.limit:
                break
        return out

    # --- Options (OP-45) -----------------------------------------------------------

    async def options_expirations(self, req: OptionsRequest) -> list[date]:
        sym = sec_parse.normalize_symbol(req.underlying)
        if sym not in _DEMO_OPTIONS_SYMBOLS:
            return []
        return _demo_expirations(self._now().date())

    async def options_chain(self, req: OptionsRequest) -> list[OptionContract]:
        return await self._demo_chain_req(req)

    async def options_greeks(self, req: OptionsRequest) -> list[OptionContract]:
        return await self._demo_chain_req(req)

    async def _demo_chain_req(self, req: OptionsRequest) -> list[OptionContract]:
        sym = sec_parse.normalize_symbol(req.underlying)
        if sym not in _DEMO_OPTIONS_SYMBOLS:
            return []
        rows = self.data.daily.get(sym, [])
        spot = float(rows[-1].close) if rows else 100.0
        today = self._now().date()
        expirations = _demo_expirations(today)
        targets = [req.expiration] if req.expiration else expirations
        result: list[OptionContract] = []
        for exp in targets:
            result.extend(_demo_chain(sym, spot, exp, today, req.option_type, req.min_oi, self.id))
        return result

    async def calendar_earnings(self, req: DateRangeRequest) -> list[EarningsEvent]:
        """Last real report (10-Q/10-K filing) plus projected ones every ~91 days."""
        symbols = [sec_parse.normalize_symbol(s) for s in req.symbols] or sorted(
            self.data.securities
        )
        events: list[EarningsEvent] = []
        for sym in symbols:
            periodic = [r for r in self.data.filings.get(sym, []) if r["form"] in {"10-Q", "10-K"}]
            if not periodic:
                continue
            last = max(periodic, key=lambda r: r["filed_at"])
            report: date = last["filed_at"].astimezone(replay.NEW_YORK).date()
            period_end: date | None = last["period_of_report"]
            estimated = False
            while report <= req.end:
                if report >= req.start:
                    event = EarningsEvent(
                        symbol=sym,
                        report_date=report,
                        time="amc",
                        fiscal_period_end=period_end,
                        estimated=estimated,
                    )
                    events.append(event)
                report, estimated = _next_weekday(report + QUARTER), True
                period_end = period_end + QUARTER if period_end else None
        events.sort(key=lambda e: (e.report_date, e.symbol))
        return events


def _next_weekday(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


# ---------------------------------------------------------------------------
# Demo options helpers (OP-45)
# ---------------------------------------------------------------------------

_DEMO_OPTIONS_SYMBOLS = ("AAPL", "NVDA", "MSFT")
_SIGMA_ATM = 0.30  # 30% base IV for demo
_RISK_FREE = 0.045
_N_STRIKES = 15
_STRIKE_STEP_PCT = 0.05  # 5% steps


def _demo_expirations(today: date) -> list[date]:
    """4 synthetic expirations: next two Fridays, next two 3rd-Fridays."""
    out: list[date] = []
    d = today + timedelta(days=1)
    # weekly: next 2 Fridays
    while len(out) < 2:
        if d.weekday() == 4:
            out.append(d)
        d += timedelta(days=1)
    # monthly: next 2 third Fridays of the month
    for month_offset in (1, 2):
        m = (today.month + month_offset - 1) % 12 + 1
        y = today.year + (today.month + month_offset - 1) // 12
        import calendar

        _, last_day = calendar.monthrange(y, m)
        fridays = [
            date(y, m, day) for day in range(1, last_day + 1) if date(y, m, day).weekday() == 4
        ]
        if len(fridays) >= 3:
            out.append(fridays[2])
    return sorted(out)


def _demo_chain(
    underlying: str,
    spot: float,
    expiry: date,
    today: date,
    option_type: str,
    min_oi: int,
    provider_id: str,
) -> list[OptionContract]:
    from cerno.quant.options import BSGreeks, bs_greeks, smile_iv, tte_years

    tte = tte_years(today, expiry)
    contracts: list[OptionContract] = []
    now = datetime.now(UTC)
    half = _N_STRIKES // 2
    for i in range(-half, half + 1):
        strike = round(spot * (1 + i * _STRIKE_STEP_PCT), 2)
        for is_call in [True, False] if option_type == "both" else [option_type == "call"]:
            otype: Literal["call", "put"] = "call" if is_call else "put"
            iv = smile_iv(_SIGMA_ATM, spot, strike)
            g: BSGreeks | None = bs_greeks(spot, strike, tte, _RISK_FREE, iv, is_call)
            if g is None:
                continue
            spread = max(0.01, g.price * 0.02)
            bid = round(max(0.01, g.price - spread / 2), 2)
            ask = round(g.price + spread / 2, 2)
            mid = round((bid + ask) / 2, 2)
            # Synthetic OI: higher near ATM
            oi = max(10, int(5000 * max(0, 1 - abs(i) * 0.3)))
            if oi < min_oi:
                continue
            itm = (strike < spot) if is_call else (strike > spot)
            # OCC-style symbol (simplified): AAPL + expiry (YYMMDD) + C/P + strike*1000
            exp_str = expiry.strftime("%y%m%d")
            cp = "C" if is_call else "P"
            strike_str = f"{int(strike * 1000):08d}"
            sym = f"O:{underlying}{exp_str}{cp}{strike_str}"
            contracts.append(
                OptionContract(
                    symbol=sym,
                    underlying=underlying,
                    expiration=expiry,
                    strike=strike,
                    option_type=otype,
                    last=round(g.price, 2),
                    bid=bid,
                    ask=ask,
                    mid=mid,
                    volume=int(oi * 0.1),
                    open_interest=oi,
                    iv=round(iv, 4),
                    delta=round(g.delta, 4),
                    gamma=round(g.gamma, 6),
                    theta=round(g.theta, 4),
                    vega=round(g.vega, 4),
                    rho=round(g.rho, 4),
                    itm=itm,
                    fetched_at=now,
                    provider=provider_id,
                )
            )
    return contracts
