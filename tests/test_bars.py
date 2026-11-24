# SPDX-License-Identifier: AGPL-3.0-or-later
"""Daily bars: adjustment factors, storage, aggregation, market cap, fetching and budgets
(MD-5, MD-30, MD-32, MD-33, MD-44)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cerno.bars.store import (
    Timeframe,
    last_close,
    read_daily,
    state,
    write_actions,
    write_daily,
)
from cerno.core.paths import DataDir
from cerno.jobs import bars
from cerno.plugin_sdk import ProviderContext, RateLimit, Window
from cerno.plugin_sdk.schemas import (
    Adjustment,
    Bar,
    Dividend,
    SharesOutstanding,
    Split,
)
from cerno.providers import ProviderLayer
from cerno.providers.budget import BudgetManager
from cerno.providers.cache import ResponseCache
from cerno.providers.circuit import CircuitBreaker
from cerno.providers.registry import ProviderRegistry
from cerno.providers.router import CapabilityRouter
from cerno.quant.adjust import DividendEvent, SplitEvent, breakpoints, factor_on
from cerno.storage import Storage, open_storage
from tests.providers.fakes import FakeClock, ScriptedProvider, scripted

NY = ZoneInfo("America/New_York")
SEC = "sec_test"
ISSUER = "iss_test"


# --- adjustment factors (hand-computed) ----------------------------------------------------


def test_split_and_dividend_factors() -> None:
    split = SplitEvent(date(2024, 6, 10), 2.0)  # 2-for-1
    dividend = DividendEvent(date(2024, 3, 1), 1.0)
    prev = {date(2024, 3, 1): 100.0}  # close on the session before the ex-date
    s = breakpoints(Adjustment.SPLIT, [split], [dividend], prev)
    assert factor_on(s, date(2024, 1, 2)) == (0.5, 2.0)
    assert factor_on(s, date(2024, 6, 7)) == (0.5, 2.0)
    assert factor_on(s, date(2024, 6, 10)) == (1.0, 1.0)  # on the ex-date: already split
    t = breakpoints(Adjustment.TOTAL, [split], [dividend], prev)
    assert factor_on(t, date(2024, 2, 29)) == pytest.approx((0.5 * 0.99, 2.0))
    assert factor_on(t, date(2024, 3, 1)) == (0.5, 2.0)
    assert factor_on(t, date(2024, 7, 1)) == (1.0, 1.0)
    assert breakpoints(Adjustment.RAW, [split], [dividend], prev) == []


def test_reverse_split_same_day_events_and_skipped_dividends() -> None:
    day = date(2024, 5, 1)
    points = breakpoints(
        Adjustment.TOTAL,
        [SplitEvent(day, 0.1), SplitEvent(date(2024, 1, 5), 1.0)],  # 1-for-10; a no-op
        [
            DividendEvent(day, 2.0),
            DividendEvent(date(2024, 2, 1), 5.0),  # no close before it: skipped
            DividendEvent(date(2024, 3, 1), 50.0),  # >= the close: skipped
        ],
        {day: 40.0, date(2024, 3, 1): 50.0},
    )
    assert [p.before for p in points] == [day]
    assert factor_on(points, date(2024, 4, 30)) == pytest.approx((10 * 0.95, 0.1))


# --- storage -------------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    with opened.duck.cursor() as cur:
        cur.execute("INSERT INTO issuer (id, name) VALUES (?, 'Test')", [ISSUER])
        cur.execute(
            "INSERT INTO security (id, issuer_id, ticker, active) VALUES (?, ?, 'TST', true)",
            [SEC, ISSUER],
        )
    yield opened
    opened.close()


def sessions(first: date, last: date) -> list[date]:
    days, d = [], first
    while d <= last:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def daily(days: list[date], close: float = 100.0, step: float = 1.0) -> list[Bar]:
    return [
        Bar(ts=datetime(d.year, d.month, d.day, tzinfo=UTC), open=close + i * step - 0.5,
            high=close + i * step + 1, low=close + i * step - 1, close=close + i * step,
            volume=1000 + i)
        for i, d in enumerate(days)
    ]  # fmt: skip


NOW = datetime(2026, 11, 20, 23, tzinfo=UTC)  # a Friday evening in New York


def test_adjusted_reads_apply_actions_after_each_bar(storage: Storage) -> None:
    days = sessions(date(2024, 2, 26), date(2024, 3, 8))
    write_daily(storage.duck, SEC, "x", daily(days), NOW)
    write_actions(
        storage.duck, SEC, "x",
        [Split(ex_date=date(2024, 3, 6), numerator=2, denominator=1)],
        [Dividend(ex_date=date(2024, 3, 1), amount=1.03)],
        NOW,
    )  # fmt: skip

    def closes(adjust: Adjustment) -> dict[date, tuple[float, float]]:
        rows = read_daily(storage.duck, SEC, ISSUER, days[0], days[-1], adjust)
        return {r.day: (round(r.close, 4), r.volume) for r in rows}

    raw, split, total = (closes(a) for a in Adjustment)
    assert raw[date(2024, 2, 29)] == (103.0, 1003)
    from cerno.app.routes_bars import _events

    events = _events(storage.duck, SEC, days[0], days[-1])
    assert [(e.t, e.kind, e.value) for e in events] == [
        (date(2024, 3, 1), "dividend", 1.03),
        (date(2024, 3, 6), "split", 2.0),
    ]
    assert split[date(2024, 2, 29)] == (51.5, 2006)  # before the split: halved, doubled
    assert split[date(2024, 3, 6)] == raw[date(2024, 3, 6)]  # ex-date and after: unchanged
    # Dividend 1.03 against Feb 29's close of 103: factor 0.99, then the split's 0.5.
    assert total[date(2024, 2, 29)] == (round(103 * 0.99 * 0.5, 4), 2006)
    assert total[date(2024, 3, 1)] == split[date(2024, 3, 1)]


def test_weekly_and_monthly_bars(storage: Storage) -> None:
    days = sessions(date(2024, 1, 1), date(2024, 2, 29))
    write_daily(storage.duck, SEC, "x", daily(days), NOW)
    weeks = read_daily(storage.duck, SEC, ISSUER, days[0], days[-1], Adjustment.RAW, Timeframe.WEEK)
    first = weeks[0]  # Mon Jan 1 .. Fri Jan 5: closes 100..104
    assert (first.day, first.open, first.high, first.low, first.close, first.volume) == (
        date(2024, 1, 1), 99.5, 105, 99, 104, sum(1000 + i for i in range(5)),
    )  # fmt: skip
    months = read_daily(
        storage.duck, SEC, ISSUER, days[0], days[-1], Adjustment.RAW, Timeframe.MONTH
    )
    assert [m.day for m in months] == [date(2024, 1, 1), date(2024, 2, 1)]
    assert months[0].close == 100 + len(sessions(date(2024, 1, 1), date(2024, 1, 31))) - 1


def test_stored_range_widens_and_completion_sticks(storage: Storage) -> None:
    write_daily(storage.duck, SEC, "x", daily(sessions(date(2024, 5, 1), date(2024, 5, 31))), NOW)
    write_daily(storage.duck, SEC, "x", daily(sessions(date(2024, 1, 1), date(2024, 1, 31))), NOW,
                complete=True)  # fmt: skip
    write_daily(storage.duck, SEC, "y", [], NOW)  # an empty answer keeps the range
    s = state(storage.duck, SEC)
    assert (s.first, s.last, s.complete, s.provider) == (
        date(2024, 1, 1), date(2024, 5, 31), True, "x",
    )  # fmt: skip


@settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    splits=st.lists(st.tuples(st.integers(0, 60), st.sampled_from([0.1, 0.5, 2.0, 3.0, 4.0])),
                    max_size=3),
    dividends=st.lists(st.tuples(st.integers(1, 60), st.floats(0.01, 5.0)), max_size=4),
    adjust=st.sampled_from(list(Adjustment)),
)  # fmt: skip
def test_sql_adjustments_match_the_reference_formula(
    storage: Storage,
    splits: list[tuple[int, float]],
    dividends: list[tuple[int, float]],
    adjust: Adjustment,
) -> None:
    days = sessions(date(2024, 1, 1), date(2024, 3, 29))
    bars_ = daily(days)
    write_daily(storage.duck, SEC, "x", bars_, NOW)
    split_rows = {days[i]: r for i, r in splits}
    div_rows = {days[i]: a for i, a in dividends}
    write_actions(
        storage.duck, SEC, "x",
        [Split(ex_date=d, numerator=r, denominator=1) for d, r in split_rows.items()],
        [Dividend(ex_date=d, amount=a) for d, a in div_rows.items()],
        NOW,
    )  # fmt: skip
    raw = {b.ts.date(): b for b in bars_}
    prev = {d: raw[days[days.index(d) - 1]].close for d in div_rows}
    points = breakpoints(
        adjust,
        [SplitEvent(d, r) for d, r in split_rows.items()],
        [DividendEvent(d, a) for d, a in div_rows.items()],
        prev,
    )
    for row in read_daily(storage.duck, SEC, ISSUER, days[0], days[-1], adjust):
        pf, vf = factor_on(points, row.day)
        assert row.close == pytest.approx(raw[row.day].close * pf)
        assert row.volume == pytest.approx(raw[row.day].volume * vf)


@settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    filings=st.lists(st.tuples(st.integers(0, 80), st.integers(0, 30), st.integers(1, 9)),
                     min_size=1, max_size=6),
)  # fmt: skip
def test_market_cap_uses_only_shares_known_that_day(
    storage: Storage, filings: list[tuple[int, int, int]]
) -> None:
    """Point in time: a share count counts from its filing date, never before (MD-44)."""
    days = sessions(date(2024, 1, 1), date(2024, 4, 30))
    write_daily(storage.duck, SEC, "x", daily(days), NOW)
    rows = []
    for as_of_i, lag, billions in filings:
        as_of = date(2024, 1, 1) + timedelta(days=as_of_i)
        filed = datetime.combine(as_of + timedelta(days=lag), datetime.min.time(), NY).replace(
            hour=23, minute=59
        )
        rows.append(SharesOutstanding(as_of=as_of, shares=billions * 1e9, filed_at=filed))
    with storage.duck.cursor() as cur:
        cur.execute("DELETE FROM shares_outstanding")
        for s in rows:
            cur.execute(
                "INSERT INTO shares_outstanding (issuer_id, as_of, shares, filed_at, provider) "
                "VALUES (?, ?, ?, ?, 'x')",
                [ISSUER, s.as_of, s.shares, s.filed_at],
            )
    for bar in read_daily(storage.duck, SEC, ISSUER, days[0], days[-1], Adjustment.RAW):
        known = [s for s in rows if s.filed_at.astimezone(NY).date() <= bar.day]  # type: ignore[union-attr]
        if not known:
            assert bar.market_cap is None
            continue
        latest_filing = max(s.filed_at.astimezone(NY).date() for s in known)  # type: ignore[union-attr]
        candidates = [s for s in known if s.filed_at.astimezone(NY).date() == latest_filing]  # type: ignore[union-attr]
        shares = max(candidates, key=lambda s: s.as_of).shares
        assert bar.market_cap == pytest.approx(bar.close * shares)


def test_last_close() -> None:
    def at(day: str, hour: int) -> datetime:
        return datetime.fromisoformat(day).replace(hour=hour, tzinfo=NY)

    assert last_close(at("2026-11-23", 10)) == date(2026, 11, 20)  # Monday morning → Friday
    assert last_close(at("2026-11-23", 17)) == date(2026, 11, 23)
    assert last_close(at("2026-11-22", 12)) == date(2026, 11, 20)  # Sunday
    assert last_close(at("2026-11-21", 18)) == date(2026, 11, 20)  # Saturday evening
    assert last_close(at("2026-11-26", 18)) == date(2026, 11, 25)  # Thanksgiving
    assert last_close(at("2026-11-27", 18)) == date(2026, 11, 27)  # early close, still a session
    assert last_close(at("2027-01-04", 9)) == date(2026, 12, 31)  # over New Year's Day


# --- fetching, backfill and budgets -----------------------------------------------------------


class History:
    """A provider's daily history: bars on every weekday from `first` to `last`."""

    def __init__(self, first: date, last: date) -> None:
        self.first, self.last = first, last
        self.requests: list[tuple[date, date, Adjustment]] = []

    def __call__(self, req: Any) -> list[Bar]:
        self.requests.append((req.start, req.end, req.adjust))
        lo, hi = max(req.start, self.first), min(req.end, self.last)
        return daily(sessions(lo, hi)) if lo <= hi else []


def make_layer(
    history: History, clock: FakeClock, limits: tuple[RateLimit, ...] = ()
) -> tuple[ProviderLayer, ScriptedProvider]:
    cls = scripted("px", rate_limits=limits or ScriptedProvider.rate_limits)
    registry = ProviderRegistry(
        [cls], {"PX_API_KEY": "k"}, ProviderContext(http=httpx.AsyncClient())
    )
    router = CapabilityRouter(
        registry, BudgetManager(clock=clock), CircuitBreaker(clock=clock),
        ResponseCache(clock=clock), clock=clock,
    )  # fmt: skip
    provider = registry.get("px")
    assert isinstance(provider, ScriptedProvider)
    provider.behaviour[bars.Capability.BARS_DAILY] = history
    return ProviderLayer(http=httpx.AsyncClient(), registry=registry, router=router), provider


def test_on_open_fetches_two_years_then_only_new_sessions(storage: Storage) -> None:
    history = History(date(2010, 1, 4), date(2026, 11, 20))
    layer, _ = make_layer(history, FakeClock(NOW))
    listing = bars.Listing(SEC, "TST")
    got = asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW))
    assert got is not None and got[0] == "px"
    assert history.requests == [(date(2026, 11, 20) - bars.FAST_PATH, date(2026, 11, 20),
                                 Adjustment.RAW)]  # fmt: skip
    assert asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW)) is None  # current
    monday = NOW + timedelta(days=3)
    history.last = date(2026, 11, 23)
    asyncio.run(bars.fetch_recent(layer, storage.duck, listing, monday))
    assert history.requests[-1][:2] == (date(2026, 11, 21), date(2026, 11, 23))
    assert state(storage.duck, SEC).last == date(2026, 11, 23)


def test_backfill_walks_back_until_the_history_starts(storage: Storage) -> None:
    history = History(date(2015, 3, 2), date(2026, 11, 20))
    layer, _ = make_layer(history, FakeClock(NOW))
    listing = bars.Listing(SEC, "TST")
    asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW))
    chunks = 0
    while not state(storage.duck, SEC).complete:
        asyncio.run(bars.backfill_one(layer, storage.duck, listing, NOW))
        chunks += 1
        assert chunks < 10
    assert state(storage.duck, SEC).first == date(2015, 3, 2)
    assert chunks == 2  # 2024→2019, then 2019→2015 (starts after the asked start: done)
    assert asyncio.run(bars.backfill_one(layer, storage.duck, listing, NOW)) == 0


def test_no_bars_is_remembered_until_the_next_close(storage: Storage) -> None:
    history = History(date(2030, 1, 1), date(2030, 1, 2))  # nothing in range
    layer, provider = make_layer(history, FakeClock(NOW))
    listing = bars.Listing(SEC, "TST")
    asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW))
    asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW + timedelta(hours=1)))
    assert provider.calls == 1
    asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW + timedelta(days=3)))
    assert provider.calls == 2


def test_background_keeps_a_reserve_of_the_daily_budget(storage: Storage) -> None:
    clock = FakeClock(NOW)
    layer, provider = make_layer(
        History(date(2000, 1, 3), date(2026, 11, 20)), clock, (RateLimit(10, Window.DAY),)
    )
    assert bars.headroom(layer, bars.Capability.BARS_DAILY) == ["px"]
    for _ in range(8):
        assert layer.router.budgets.try_spend("px")
    assert bars.headroom(layer, bars.Capability.BARS_DAILY) == []  # 2 left = the 20% reserve
    listing = bars.Listing(SEC, "TST")
    with pytest.raises(bars.NoHeadroomError):
        asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW, background=True))
    assert asyncio.run(bars.fetch_recent(layer, storage.duck, listing, NOW)) is not None
    assert provider.calls == 1  # the interactive open still went through


def test_simulated_free_budget_is_never_exceeded_in_a_day(storage: Storage) -> None:
    """MD-5 acceptance: a 250 calls/day plan, background backfill of many securities plus
    interactive opens every 15 minutes for 24 hours, never goes over 250 in a UTC day."""
    clock = FakeClock(datetime(2026, 11, 20, 0, 5, tzinfo=UTC))
    layer, provider = make_layer(
        History(date(1995, 1, 2), date(2026, 11, 20)), clock, (RateLimit(250, Window.DAY),)
    )
    with storage.duck.cursor() as cur:
        for i in range(120):
            cur.execute(
                "INSERT INTO security (id, issuer_id, ticker, active) VALUES (?, ?, ?, true)",
                [f"sec_{i}", ISSUER, f"T{i}"],
            )
    listings = [bars.Listing(f"sec_{i}", f"T{i}") for i in range(120)]

    async def background() -> None:
        for listing in listings:
            try:
                await bars.fetch_recent(layer, storage.duck, listing, clock.now(), background=True)
                while not state(storage.duck, listing.security_id).complete:
                    await bars.backfill_one(layer, storage.duck, listing, clock.now())
            except bars.NoHeadroomError:
                return

    opened = 0
    for quarter_hour in range(96):
        if quarter_hour % 8 == 0:
            asyncio.run(background())  # the job, re-run every 2 hours
        listing = listings[(quarter_hour * 7) % len(listings)]
        try:
            asyncio.run(bars.fetch_recent(layer, storage.duck, listing, clock.now()))
            opened += 1
        except bars.AllProvidersFailedError:
            pass  # out of budget: the open shows stored data
        clock.advance(minutes=15)
    used = layer.router.budgets.usage("px")[0]
    assert provider.calls <= 250 and used.used <= 250
    assert provider.calls > 200  # the budget was actually put to use
    assert opened > 0


# --- API -----------------------------------------------------------------------------------


def wait_for(client: TestClient, kind: str) -> dict[str, Any]:
    for _ in range(1500):
        jobs = {j["kind"]: j for j in client.get("/api/v1/jobs").json()["data"]}
        if jobs.get(kind, {}).get("finished_at"):
            return jobs[kind]
        client.portal.call(asyncio.sleep, 0.02)  # type: ignore[attr-defined]
    raise AssertionError(f"{kind} did not finish")


def test_demo_prices_through_the_api(client: TestClient) -> None:
    client.post("/api/v1/jobs/schedules/sync_universe/run", json={})
    job = wait_for(client, "sync_bars_daily")
    assert job["state"] == "succeeded" and "securities updated" in job["message"], job

    body = client.get("/api/v1/bars/aapl").json()
    data, meta = body["data"], body["meta"]
    assert meta["provider"] == "demo" and meta["missing_capabilities"] == []
    assert data["symbol"] == "AAPL" and data["tf"] == "1d" and data["adjust"] == "split"
    span = sessions(date.fromisoformat(data["start"]), date.fromisoformat(data["end"]))
    assert 240 <= len(data["bars"]) <= len(span)  # one year of sessions (demo: weekdays)
    days = [b["t"] for b in data["bars"]]
    assert days == sorted(days) and data["history_complete"]
    assert data["bars"][-1]["market_cap"] > 1e11

    weekly = client.get("/api/v1/bars/AAPL", params={"tf": "1w", "from": "2024-01-01"}).json()
    assert 50 < len(weekly["data"]["bars"]) < len(days) * 3
    assert client.get("/api/v1/bars/NOPE").status_code == 404
    bad = client.get("/api/v1/bars/AAPL", params={"from": "2025-01-02", "to": "2025-01-01"})
    assert bad.status_code == 422


def two_layer(history: History, clock: FakeClock) -> tuple[ProviderLayer, ScriptedProvider]:
    """A real provider `px` plus a stand-in for the always-on demo provider."""
    classes = [scripted("px", quality=80), scripted("demo", quality=10)]
    registry = ProviderRegistry(
        classes, {"PX_API_KEY": "k", "DEMO_API_KEY": "k"}, ProviderContext(http=httpx.AsyncClient())
    )
    router = CapabilityRouter(
        registry, BudgetManager(clock=clock), CircuitBreaker(clock=clock),
        ResponseCache(clock=clock), clock=clock,
    )  # fmt: skip
    real = registry.get("px")
    assert isinstance(real, ScriptedProvider)
    real.behaviour[bars.Capability.BARS_DAILY] = history
    return ProviderLayer(http=httpx.AsyncClient(), registry=registry, router=router), real


def test_demo_never_fills_in_for_a_real_provider(storage: Storage) -> None:
    layer, real = two_layer(History(date(2010, 1, 4), date(2026, 11, 20)), FakeClock(NOW))
    assert bars.sources(layer, bars.Capability.BARS_DAILY) == ["px"]

    def down(_req: Any) -> Any:
        raise httpx.ConnectError("down")

    real.behaviour[bars.Capability.BARS_DAILY] = down
    with pytest.raises(bars.AllProvidersFailedError):
        asyncio.run(bars.fetch_recent(layer, storage.duck, bars.Listing(SEC, "TST"), NOW))
    assert state(storage.duck, SEC).last is None  # no simulated bars stored


def test_demo_bars_are_replaced_once_a_real_provider_is_added(storage: Storage) -> None:
    write_daily(storage.duck, SEC, "demo", daily(sessions(date(2021, 1, 4), date(2026, 11, 20))),
                NOW, complete=True)  # fmt: skip
    history = History(date(2010, 1, 4), date(2026, 11, 20))
    layer, _ = two_layer(history, FakeClock(NOW))
    got = asyncio.run(bars.fetch_recent(layer, storage.duck, bars.Listing(SEC, "TST"), NOW))
    assert got is not None and got[0] == "px"
    s = state(storage.duck, SEC)
    assert s.provider == "px" and not s.complete  # history will be backfilled from px
    with storage.duck.cursor() as cur:
        providers = cur.execute("SELECT DISTINCT provider FROM bar_1d").fetchall()
    assert providers == [("px",)]


def test_hourly_limits_are_reported_and_waited_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """The prices job waits out an hourly limit (Tiingo free: 50/hour) instead of failing."""
    from cerno.jobs import builtin

    clock = FakeClock(NOW)
    layer, provider = make_layer(
        History(date(2026, 1, 5), date(2026, 1, 9)), clock, (RateLimit(1, Window.HOUR),)
    )

    async def fake_sleep(seconds: float) -> None:
        clock.advance(seconds=seconds)

    monkeypatch.setattr(builtin.asyncio, "sleep", fake_sleep)
    waits: list[timedelta] = []

    async def note(wait: timedelta) -> None:
        waits.append(wait)

    def call() -> Any:
        return layer.router.call(
            bars.Capability.BARS_DAILY,
            bars.BarsRequest(symbol="TST", start=date(2026, 1, 5), end=date(2026, 1, 9)),
            use_cache=False,
        )

    async def twice() -> None:
        for _ in range(2):
            await builtin._within_budget(layer, call, builtin.MAX_PRICES_WAIT, note)

    asyncio.run(twice())
    assert provider.calls == 2 and len(waits) == 1
    assert timedelta(0) < waits[0] <= timedelta(hours=1)
    with pytest.raises(bars.AllProvidersFailedError):  # the default 60 s limit gives up
        asyncio.run(builtin._within_budget(layer, call))
