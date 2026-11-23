# SPDX-License-Identifier: AGPL-3.0-or-later
"""Demo provider: contract kit (offline) plus replay, calendar and dataset-build rules."""

from __future__ import annotations

import itertools
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import ClassVar

import httpx
import pytest

from cerno.plugin_sdk import Capability, NotFoundError, ProviderContext
from cerno.plugin_sdk.schemas import (
    BarsRequest,
    DateRangeRequest,
    FilingsRequest,
    FundamentalsRequest,
    IntradayBarsRequest,
    NewsRequest,
    PeriodType,
    QuotesRequest,
    SearchRequest,
    StreamRequest,
    SymbolRequest,
    UniverseRequest,
)
from cerno.plugin_sdk.testing import ProviderContract
from cerno.providers import build_provider_layer
from cerno.providers.builtin.demo import DemoConfig, DemoProvider, build, replay, synth
from cerno.providers.builtin.demo.news import EVENTS, load_news
from cerno.providers.builtin.demo.store import SEC_TABLES, default_data_dir, read_table
from cerno.providers.builtin.demo.universe import ETFS, TICKERS

NOW = datetime.now(UTC)


class TestDemoContract(ProviderContract):
    provider_cls = DemoProvider
    config = DemoConfig(tick_interval=0.01)
    samples: ClassVar = {
        Capability.REFERENCE_SEARCH: SearchRequest(query="nvidia"),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="NVDA"),
        Capability.REFERENCE_UNIVERSE: UniverseRequest(),
        Capability.QUOTES_SNAPSHOT: QuotesRequest(symbols=["AAPL", "NVDA", "NOPE"]),
        Capability.QUOTES_STREAM: StreamRequest(symbols=["AAPL"]),
        Capability.BARS_DAILY: BarsRequest(
            symbol="AAPL", start=date(2000, 1, 1), end=date(2100, 1, 1)
        ),
        Capability.BARS_INTRADAY: IntradayBarsRequest(
            symbol="AAPL",
            start=NOW - timedelta(hours=2),
            end=NOW + timedelta(days=1),
            interval_minutes=5,
        ),
        Capability.FUNDAMENTALS_FACTS_ASREPORTED: FundamentalsRequest(
            symbol="MSFT", concepts=["NetIncomeLoss"]
        ),
        Capability.FUNDAMENTALS_SHARES: SymbolRequest(symbol="MSFT"),
        Capability.ESTIMATES_CONSENSUS: SymbolRequest(symbol="NVDA"),
        Capability.ESTIMATES_SURPRISES: SymbolRequest(symbol="NVDA"),
        Capability.CALENDAR_EARNINGS: DateRangeRequest(
            start=NOW.date() - timedelta(days=120), end=NOW.date() + timedelta(days=120)
        ),
        Capability.FILINGS_LIST: FilingsRequest(symbol="NVDA", forms=["10-K"]),
        Capability.NEWS_HEADLINES: NewsRequest(symbols=["NVDA"], limit=10),
    }


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self.t = now

    def now(self) -> datetime:
        return self.t


def _provider(now: datetime) -> tuple[DemoProvider, FixedClock]:
    clock = FixedClock(now)
    ctx = ProviderContext(http=httpx.AsyncClient(), clock=clock)
    return DemoProvider(DemoConfig(), ctx), clock


def test_dataset_covers_all_tickers_and_sectors() -> None:
    securities = read_table(default_data_dir() / "securities.parquet")
    assert sorted(r["symbol"] for r in securities) == sorted(TICKERS)
    assert len({r["sector"] for r in securities}) == 11


def test_session_dates_end_yesterday_and_skip_weekends() -> None:
    monday = datetime(2026, 11, 23, 15, tzinfo=UTC)
    dates = replay.session_dates(6, monday)
    assert dates[-1] == date(2026, 11, 20)  # previous Friday
    assert dates[0] == date(2026, 11, 13) and all(d.weekday() < 5 for d in dates)


async def test_daily_bars_are_time_shifted_and_valid() -> None:
    provider, _ = _provider(datetime(2026, 11, 25, 15, tzinfo=UTC))
    bars = await provider.bars_daily(
        BarsRequest(symbol="nvda", start=date(2000, 1, 1), end=date(2100, 1, 1))
    )
    assert len(bars) == build.N_SESSIONS and bars[-1].ts == datetime(2026, 11, 24, tzinfo=UTC)
    assert all(b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high for b in bars)
    one = await provider.bars_daily(
        BarsRequest(symbol="NVDA", start=date(2026, 11, 24), end=date(2026, 11, 24))
    )
    assert one == [bars[-1]]


async def test_replay_is_continuous_and_loops() -> None:
    start = datetime(2026, 11, 25, tzinfo=UTC)
    start -= timedelta(seconds=start.timestamp() % replay.LOOP_SECONDS)  # loop boundary
    provider, clock = _provider(start)
    last_close = provider.data.daily["AAPL"][-1].close
    first = (await provider.quotes_snapshot(QuotesRequest(symbols=["AAPL"])))[0]
    assert abs(first.last - last_close) / last_close < 0.002  # loop starts at the last close
    assert first.prev_close == last_close and first.venue == "DEMO"
    prices = []
    for step in range(0, replay.LOOP_SECONDS, 7):
        clock.t = start + timedelta(seconds=step)
        prices.append((await provider.quotes_snapshot(QuotesRequest(symbols=["AAPL"])))[0].last)
    jumps = [abs(b - a) / a for a, b in itertools.pairwise(prices)]
    assert max(jumps) < 0.01  # no gaps, including across the session switch
    clock.t = start + timedelta(seconds=replay.LOOP_SECONDS)
    again = (await provider.quotes_snapshot(QuotesRequest(symbols=["AAPL"])))[0]
    assert again.last == first.last  # deterministic loop


async def test_quote_session_stats() -> None:
    start = datetime(2026, 11, 25, tzinfo=UTC)
    start -= timedelta(seconds=start.timestamp() % replay.LOOP_SECONDS)
    provider, _clock = _provider(start + timedelta(minutes=500, seconds=30))  # in session 2
    q = (await provider.quotes_snapshot(QuotesRequest(symbols=["AAPL"])))[0]
    minutes = provider.data.minutes["AAPL"]
    assert q.prev_close == minutes[synth.SESSION_MINUTES - 1].close
    assert q.open == minutes[synth.SESSION_MINUTES].open
    assert q.low is not None and q.high is not None and q.low <= q.last <= q.high
    assert q.bid is not None and q.ask is not None and q.bid < q.last < q.ask


async def test_intraday_bars_end_at_now_and_bucket() -> None:
    now = datetime(2026, 11, 25, 14, 37, 20, tzinfo=UTC)
    provider, _ = _provider(now)
    one = await provider.bars_intraday(
        IntradayBarsRequest(symbol="AAPL", start=now - timedelta(hours=1), end=now)
    )
    # 13:38 … 14:36: the 13:37 minute starts before `start`, 14:37 is still in progress
    assert len(one) == 59 and one[-1].ts == datetime(2026, 11, 25, 14, 36, tzinfo=UTC)
    five = await provider.bars_intraday(
        IntradayBarsRequest(
            symbol="AAPL", start=now - timedelta(hours=1), end=now, interval_minutes=5
        )
    )
    assert all(b.ts.minute % 5 == 0 for b in five)
    assert sum(b.volume for b in five) == pytest.approx(sum(b.volume for b in one))
    assert five[-1].close == one[-1].close


async def test_unknown_symbols_are_not_found() -> None:
    provider, _ = _provider(NOW)
    with pytest.raises(NotFoundError):
        await provider.reference_profile(SymbolRequest(symbol="ZZZZ"))
    with pytest.raises(NotFoundError):
        await provider.quotes_snapshot(QuotesRequest(symbols=["ZZZZ"]))
    with pytest.raises(NotFoundError):
        await anext(provider.quotes_stream(StreamRequest(symbols=["ZZZZ"])))
    assert await provider.reference_universe(UniverseRequest(security_types=["adr"])) == []
    etfs = await provider.reference_universe(UniverseRequest(security_types=["etf"]))
    assert [(r.symbol, r.security_type) for r in etfs] == [
        ("SPY", "etf"),
        ("QQQ", "etf"),
        ("IWM", "etf"),
    ]  # the index ETFs: prices only


async def test_facts_filter_by_period() -> None:
    provider, _ = _provider(NOW)
    annual = await provider.fundamentals_facts_asreported(
        FundamentalsRequest(
            symbol="AAPL", period=PeriodType.ANNUAL, concepts=["us-gaap:NetIncomeLoss"]
        )
    )
    assert annual and {f.period_type for f in annual} == {PeriodType.ANNUAL}
    assert all(
        f.filed_at.date() >= f.period_end for f in annual
    )  # PIT: never public before period end


async def test_earnings_calendar_projects_quarterly() -> None:
    provider, _ = _provider(NOW)
    events = await provider.calendar_earnings(
        DateRangeRequest(
            start=date(2020, 1, 1), end=NOW.date() + timedelta(days=400), symbols=["AAPL"]
        )
    )
    real = [e for e in events if not e.estimated]
    projected = [e for e in events if e.estimated]
    assert len(real) == 1 and len(projected) >= 4
    gaps = {(b.report_date - a.report_date).days for a, b in itertools.pairwise(events)}
    assert gaps <= {91, 92, 93}
    assert all(e.report_date.weekday() < 5 for e in events)


def test_news_dataset_rules() -> None:
    items = load_news(default_data_dir() / "news")
    assert len(items) >= 300
    assert len({n.id for n in items}) == len(items)
    mentioned = {s for n in items for s in n.entities}
    assert mentioned <= set(TICKERS) and mentioned == set(TICKERS)  # every ticker has news
    assert {n.event for n in items} <= EVENTS
    assert all(-1 <= v <= 1 for n in items for v in n.entities.values())
    # entity-level sentiment: some items are good for one name and bad for another
    assert (
        sum(
            1
            for n in items
            if min(n.entities.values(), default=0) < 0 < max(n.entities.values(), default=0)
        )
        >= 10
    )
    sentiments = [v for n in items for v in n.entities.values()]
    assert 0.2 < sum(v < 0 for v in sentiments) / len(sentiments) < 0.5  # mixed, mostly positive


async def test_news_headlines_time_shift_and_focus() -> None:
    now = datetime(2026, 11, 25, 15, tzinfo=UTC)
    provider, _ = _provider(now)
    everything = await provider.news_headlines(NewsRequest(limit=500))
    assert len(everything) >= 300 and everything[0].published_at <= now
    assert [i.published_at for i in everything] == sorted(
        (i.published_at for i in everything), reverse=True
    )
    assert all(i.source == "Demo Wire" and ".invalid/" in i.url for i in everything)

    mixed = next(
        n for n in provider.data.news if n.entities.get("COST", 0) > 0 > n.entities.get("WMT", 0)
    )
    for symbol in ("COST", "WMT"):
        items = await provider.news_headlines(NewsRequest(symbols=[symbol.lower()], limit=500))
        assert all(symbol in i.symbols for i in items)
        hit = next(i for i in items if i.id == f"demo-{mixed.id}")
        assert hit.provider_sentiment == mixed.entities[symbol]  # sentiment toward the asked name

    recent = await provider.news_headlines(NewsRequest(since=now - timedelta(hours=24), limit=500))
    assert recent and all(i.published_at >= now - timedelta(hours=24) for i in recent)
    assert len(await provider.news_headlines(NewsRequest(limit=3))) == 3
    macro = next(i for i in everything if not i.symbols)
    assert macro.provider_sentiment is None


def test_build_is_deterministic(tmp_path: Path) -> None:
    for run in ("a", "b"):
        out = tmp_path / run
        out.mkdir()
        for table in SEC_TABLES:
            shutil.copy(default_data_dir() / f"{table}.parquet", out / f"{table}.parquet")
        counts = build.build_synthetic(out, n_sessions=60)
        priced = len(TICKERS) + len(ETFS)  # the index ETFs have prices only
        assert counts["bars_1d"] == 60 * priced
        assert counts["bars_1m"] == synth.LOOP_MINUTES * priced
    for name in ("bars_1d", "bars_1m", "estimates", "surprises"):
        a, b = (tmp_path / r / f"{name}.parquet" for r in "ab")
        assert a.read_bytes() == b.read_bytes(), name


async def test_fetch_sec_writes_tables(tmp_path: Path) -> None:
    def entry(**kw: object) -> dict[str, object]:
        return {"accn": "A1", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-10-31"} | kw

    eps = [entry(start="2024-09-29", end="2025-09-27", val=7.46)]
    old = entry(start="2013-09-29", end="2014-09-27", val=1)
    routes = {
        "https://www.sec.gov/files/company_tickers_exchange.json": {
            "fields": ["cik", "name", "ticker", "exchange"],
            "data": [[320193, "Apple Inc.", "AAPL", "Nasdaq"]],
        },
        "https://data.sec.gov/submissions/CIK0000320193.json": {
            "cik": "320193", "name": "Apple Inc.", "sic": "3571", "exchanges": ["Nasdaq"],
            "filings": {"recent": {
                "accessionNumber": ["A1", "A0"], "filingDate": ["2025-10-31", "2025-10-30"],
                "reportDate": ["2025-09-27", ""], "form": ["10-K", "SC 13G"],
                "acceptanceDateTime": ["2025-10-31T20:01:00.000Z", ""],
                "primaryDocument": ["aapl.htm", "x.htm"], "primaryDocDescription": ["10-K", ""],
            }},
        },
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json": {
            "facts": {"us-gaap": {
                "EarningsPerShareDiluted": {"units": {"USD/shares": eps}},
                "NetIncomeLoss": {"units": {"USD": [old]}},
            }},
        },
    }  # fmt: skip

    def handler(request: httpx.Request) -> httpx.Response:
        body = routes.get(str(request.url))
        return httpx.Response(200, json=body) if body else httpx.Response(404)

    await build.fetch_sec(tmp_path, "t t@x.invalid", ["AAPL"], httpx.MockTransport(handler))
    securities = read_table(tmp_path / "securities.parquet")
    assert securities[0]["sector"] == "Information Technology"
    facts = read_table(tmp_path / "facts.parquet")
    assert [f["concept"] for f in facts] == ["us-gaap:EarningsPerShareDiluted"]  # pre-2015 dropped
    assert read_table(tmp_path / "shares.parquet") == []  # no cover-page shares → empty table
    assert [f["form"] for f in read_table(tmp_path / "filings.parquet")] == ["10-K"]


def test_main_requires_sec_tables(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        build.main(["--out", str(tmp_path)])
    assert "--fetch-sec" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        build.main(["--out", str(tmp_path), "--fetch-sec"])  # no CERNO_SEC_USER_AGENT
    for table in SEC_TABLES:
        shutil.copy(default_data_dir() / f"{table}.parquet", tmp_path / f"{table}.parquet")
    assert build.main(["--out", str(tmp_path)]) == 0
    assert (tmp_path / "manifest.json").is_file()


def test_intraday_loop_returns_to_start() -> None:
    loop = synth.intraday_loop("XYZ", "Energy", 100.0, 1e6, seed=1)
    assert len(loop) == synth.LOOP_MINUTES
    assert loop[0].open == 100.0 and loop[-1].close == 100.0
    assert all(a.close == b.open for a, b in itertools.pairwise(loop))


def test_sector_names_comove_more_than_cross_sector() -> None:
    specs = [
        synth.PriceSpec("XOM", "Energy", 100, 1e6),
        synth.PriceSpec("CVX", "Energy", 100, 1e6),
        synth.PriceSpec("NEE", "Utilities", 100, 1e6),
    ]
    paths = synth.simulate_daily(specs, 750, seed=7)

    def returns(s: str) -> list[float]:
        closes = [b.close for b in paths[s]]
        return [b / a - 1 for a, b in itertools.pairwise(closes)]

    def corr(x: list[float], y: list[float]) -> float:
        mx, my = sum(x) / len(x), sum(y) / len(y)
        cov = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
        return float(cov / (sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)) ** 0.5)

    same = corr(returns("XOM"), returns("CVX"))
    cross = corr(returns("XOM"), returns("NEE"))
    assert same > cross + 0.2
    vol = (sum(r * r for r in returns("NEE")) / 749 * 252) ** 0.5
    assert 0.12 < vol < 0.30  # annualized vol in a realistic band for a utility
    assert all(p[-1].close == 100 for p in paths.values())


async def test_registry_enables_demo_without_config() -> None:
    layer = build_provider_layer(None, environ={})
    try:
        assert "demo" in layer.registry.instances
        assert "sec_edgar" not in layer.registry.instances  # needs CERNO_SEC_USER_AGENT
        routed = await layer.router.call(
            Capability.QUOTES_SNAPSHOT, QuotesRequest(symbols=["MSFT"])
        )
        assert routed.provider == "demo" and routed.delayed is False
    finally:
        await layer.aclose()


async def test_index_etfs_have_prices_but_no_company() -> None:
    demo = DemoProvider(DemoConfig(), ProviderContext(http=httpx.AsyncClient()))
    quotes = await demo.quotes_snapshot(QuotesRequest(symbols=["SPY", "QQQ", "IWM"]))
    assert [q.symbol for q in quotes] == ["SPY", "QQQ", "IWM"]
    bars = await demo.bars_daily(
        BarsRequest(symbol="SPY", start=date(2000, 1, 1), end=date(2100, 1, 1))
    )
    assert bars[-1].close == 650.0
    with pytest.raises(NotFoundError):
        await demo.reference_profile(SymbolRequest(symbol="SPY"))
