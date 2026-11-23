# SPDX-License-Identifier: AGPL-3.0-or-later
"""Intraday rolling window: storage, aggregation, adjustments, fetching, pruning and the API
(MD-31, MD-32, MD-33)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from cerno.bars.intraday import IntradayTf, prune, read_intraday, state, write_minutes
from cerno.bars.store import write_actions, write_daily
from cerno.core.paths import DataDir
from cerno.jobs import intraday
from cerno.jobs.bars import Listing
from cerno.plugin_sdk import Capability, CapabilitySpec, ProviderContext
from cerno.plugin_sdk.schemas import Adjustment, Bar, IntradayBarsRequest, Split
from cerno.providers import ProviderLayer
from cerno.providers.budget import BudgetManager
from cerno.providers.cache import ResponseCache
from cerno.providers.circuit import CircuitBreaker
from cerno.providers.registry import ProviderRegistry
from cerno.providers.router import CapabilityRouter
from cerno.storage import Storage, open_storage
from tests.providers.fakes import FakeClock, ScriptedProvider

NY = ZoneInfo("America/New_York")
SEC = "sec_test"
ISSUER = "iss_test"
LISTING = Listing(SEC, "TST")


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


def ny(day: date, hh: int, mm: int) -> datetime:
    return datetime.combine(day, time(hh, mm), NY).astimezone(UTC)


def minutes(
    day: date,
    first: tuple[int, int] = (4, 0),
    last: tuple[int, int] = (19, 59),
    price: float = 100.0,
) -> list[Bar]:
    """One bar per minute between two New York times; close rises 0.01 per minute."""
    out, t, end = [], ny(day, *first), ny(day, *last)
    while t <= end:
        c = price + 0.01 * len(out)
        out.append(Bar(ts=t, open=c - 0.005, high=c + 0.02, low=c - 0.02, close=c, volume=10))
        t += timedelta(minutes=1)
    return out  # fmt: skip


DAY = date(2026, 11, 18)  # a Wednesday
NOW = ny(date(2026, 11, 20), 20, 30)


def test_regular_session_buckets_align_to_the_open(storage: Storage) -> None:
    write_minutes(storage.duck, SEC, "x", minutes(DAY), ny(DAY, 4, 0), NOW)
    start, end = ny(DAY, 0, 0), ny(DAY, 23, 59)
    one = read_intraday(storage.duck, SEC, start, end, IntradayTf.MIN1)
    assert len(one) == 390 and one[0].ts == ny(DAY, 9, 30) and one[-1].ts == ny(DAY, 15, 59)
    assert len(read_intraday(storage.duck, SEC, start, end, IntradayTf.MIN1, extended=True)) == 960
    five = read_intraday(storage.duck, SEC, start, end, IntradayTf.MIN5)
    assert len(five) == 78
    first = five[0]  # 09:30..09:34: minutes 330..334 of the day's series
    assert first.open == pytest.approx(100 + 3.30 - 0.005)
    assert first.close == pytest.approx(100 + 3.34)
    assert first.high == pytest.approx(100 + 3.34 + 0.02) and first.volume == 50
    hours = read_intraday(storage.duck, SEC, start, end, IntradayTf.HOUR)
    assert [h.ts.astimezone(NY).strftime("%H:%M") for h in hours] == [
        "09:30", "10:30", "11:30", "12:30", "13:30", "14:30", "15:30",
    ]  # fmt: skip
    assert hours[-1].volume == 300  # 15:30-16:00 is a half hour


def test_buckets_stay_on_the_open_across_daylight_saving(storage: Storage) -> None:
    before, after = date(2026, 10, 30), date(2026, 11, 2)  # DST ends Sunday Nov 1
    for day in (before, after):
        write_minutes(storage.duck, SEC, "x", minutes(day, (9, 30), (10, 29)), ny(day, 9, 30), NOW)
    hours = read_intraday(storage.duck, SEC, ny(before, 0, 0), ny(after, 23, 0), IntradayTf.HOUR)
    assert [h.ts for h in hours] == [ny(before, 9, 30), ny(after, 9, 30)]
    assert {h.ts.astimezone(UTC).hour for h in hours} == {13, 14}  # EDT, then EST


def test_minutes_before_a_split_are_adjusted(storage: Storage) -> None:
    friday, monday = date(2026, 11, 13), date(2026, 11, 16)
    for day in (friday, monday):
        write_minutes(storage.duck, SEC, "x", minutes(day, (9, 30), (9, 31)), ny(day, 9, 30), NOW)
    write_daily(storage.duck, SEC, "x", [], NOW)
    write_actions(storage.duck, SEC, "x", [Split(ex_date=monday, numerator=4, denominator=1)],
                  [], NOW)  # fmt: skip
    rows = read_intraday(storage.duck, SEC, ny(friday, 0, 0), ny(monday, 23, 0), IntradayTf.MIN1)
    assert [round(r.close, 4) for r in rows] == [25.0, 25.0025, 100.0, 100.01]
    assert [r.volume for r in rows] == [40, 40, 10, 10]
    raw = read_intraday(storage.duck, SEC, ny(friday, 0, 0), ny(monday, 23, 0), IntradayTf.MIN1,
                        Adjustment.RAW)  # fmt: skip
    assert raw[0].close == 100.0


def test_prune_drops_minutes_older_than_the_window(storage: Storage) -> None:
    write_minutes(storage.duck, SEC, "x", minutes(DAY, (9, 30), (9, 39)), ny(DAY, 9, 30), NOW)
    assert prune(storage.duck, ny(DAY, 9, 35)) == 5
    s = state(storage.duck, SEC)
    assert s.covered_from == ny(DAY, 9, 35) and s.last == ny(DAY, 9, 39)
    assert prune(storage.duck, ny(DAY, 10, 0)) == 5
    assert state(storage.duck, SEC).last is None


# --- fetching -----------------------------------------------------------------------------


class MinuteProvider(ScriptedProvider):
    id = "mx"
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_INTRADAY: CapabilitySpec(quality=60),
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.requests: list[tuple[datetime, datetime]] = []

    async def bars_intraday(self, req: IntradayBarsRequest) -> list[Bar]:
        self.calls += 1
        self.requests.append((req.start, req.end))
        out, d = [], req.start.astimezone(NY).date()
        while d <= req.end.astimezone(NY).date():
            if d.weekday() < 5:
                out += [b for b in minutes(d, (9, 30), (15, 59)) if req.start <= b.ts < req.end]
            d += timedelta(days=1)
        return out


def make_layer(clock: FakeClock) -> tuple[ProviderLayer, MinuteProvider]:
    registry = ProviderRegistry(
        [MinuteProvider], {"MX_API_KEY": "k"}, ProviderContext(http=httpx.AsyncClient())
    )
    router = CapabilityRouter(
        registry, BudgetManager(clock=clock), CircuitBreaker(clock=clock),
        ResponseCache(clock=clock), clock=clock,
    )  # fmt: skip
    provider = registry.get("mx")
    assert isinstance(provider, MinuteProvider)
    return ProviderLayer(http=httpx.AsyncClient(), registry=registry, router=router), provider


def test_open_fetches_five_days_then_only_new_minutes(storage: Storage) -> None:
    layer, provider = make_layer(FakeClock(NOW))
    got = asyncio.run(intraday.fetch_recent(layer, storage.duck, LISTING, NOW))
    assert got == ("mx", 5 * 390)  # from Sunday 20:30: Monday..Friday
    assert provider.requests == [(NOW - intraday.FAST_PATH, NOW)]
    assert asyncio.run(intraday.fetch_recent(layer, storage.duck, LISTING, NOW)) is None  # < 60 s
    later = NOW + timedelta(days=3)  # Monday evening
    asyncio.run(intraday.fetch_recent(layer, storage.duck, LISTING, later))
    assert provider.requests[-1] == (ny(date(2026, 11, 20), 16, 0), later)
    assert state(storage.duck, SEC).last == ny(date(2026, 11, 23), 15, 59)


def test_a_long_gap_starts_the_window_over(storage: Storage) -> None:
    layer, provider = make_layer(FakeClock(NOW))
    asyncio.run(intraday.fetch_recent(layer, storage.duck, LISTING, NOW))
    much_later = NOW + timedelta(days=12)
    asyncio.run(intraday.fetch_recent(layer, storage.duck, LISTING, much_later))
    assert provider.requests[-1] == (much_later - intraday.FAST_PATH, much_later)
    s = state(storage.duck, SEC)
    assert s.covered_from == much_later - intraday.FAST_PATH


def test_backfill_covers_the_window_then_stops(storage: Storage) -> None:
    layer, _ = make_layer(FakeClock(NOW))
    asyncio.run(intraday.fetch_recent(layer, storage.duck, LISTING, NOW, 30))
    chunks = 0
    while asyncio.run(intraday.backfill_one(layer, storage.duck, LISTING, NOW, 30)) is not None:
        chunks += 1
        assert chunks < 10
    assert chunks == 4  # 25 days left in 7-day chunks
    assert state(storage.duck, SEC).covered_from == NOW - timedelta(days=30)
    rows = read_intraday(storage.duck, SEC, NOW - timedelta(days=30), NOW, IntradayTf.MIN1)
    sessions = {r.ts.astimezone(NY).date() for r in rows}
    assert len(rows) == len(sessions) * 390 and len(sessions) in (21, 22)


def test_demo_minutes_are_not_stored(storage: Storage) -> None:
    clock = FakeClock(NOW)
    layer, _ = make_layer(clock)
    assert intraday.stored_source(layer)
    empty = ProviderLayer(
        http=layer.http,
        registry=ProviderRegistry([], {}, ProviderContext(http=layer.http)),
        router=CapabilityRouter(
            ProviderRegistry([], {}, ProviderContext(http=layer.http)), BudgetManager(clock=clock),
            CircuitBreaker(clock=clock), ResponseCache(clock=clock), clock=clock,
        ),
    )  # fmt: skip
    assert not intraday.stored_source(empty)
    assert asyncio.run(intraday.fetch_recent(empty, storage.duck, LISTING, NOW)) is None


# --- API and job --------------------------------------------------------------------------


def wait_for(client: TestClient, kind: str) -> dict[str, Any]:
    for _ in range(1500):
        jobs = {j["kind"]: j for j in client.get("/api/v1/jobs").json()["data"]}
        if jobs.get(kind, {}).get("finished_at"):
            return jobs[kind]
        client.portal.call(asyncio.sleep, 0.02)  # type: ignore[attr-defined]
    raise AssertionError(f"{kind} did not finish")


def test_demo_serves_a_simulated_session(client: TestClient) -> None:
    client.post("/api/v1/jobs/schedules/sync_universe/run", json={})
    wait_for(client, "sync_universe")
    body = client.get("/api/v1/bars/AAPL/intraday", params={"tf": "5m"}).json()
    data, meta = body["data"], body["meta"]
    assert meta["provider"] == "demo" and meta["missing_capabilities"] == []
    assert data["stored"] is False and data["tf"] == "5m" and len(data["bars"]) > 50
    ts = [b["t"] for b in data["bars"]]
    assert ts == sorted(ts)
    run = client.post("/api/v1/jobs/schedules/sync_bars_intraday/run", json={}).json()
    assert run["kind"] == "sync_bars_intraday"
    job = wait_for(client, "sync_bars_intraday")
    assert job["state"] == "skipped" and "simulated" in job["message"]
    assert client.get("/api/v1/bars/NOPE/intraday").status_code == 404
    bad = client.get(
        "/api/v1/bars/AAPL/intraday",
        params={"from": "2026-11-20T15:00:00Z", "to": "2026-11-20T14:00:00Z"},
    )
    assert bad.status_code == 422


def test_api_reads_the_stored_window(client: TestClient) -> None:
    client.post("/api/v1/jobs/schedules/sync_universe/run", json={})
    wait_for(client, "sync_universe")
    layer, _ = make_layer(FakeClock(datetime.now(UTC)))
    client.app.state.providers = layer  # type: ignore[attr-defined]
    now = datetime.now(UTC)
    body = client.get(
        "/api/v1/bars/AAPL/intraday",
        params={"tf": "1h", "from": (now - timedelta(days=5)).isoformat()},
    ).json()
    data, meta = body["data"], body["meta"]
    assert data["stored"] is True and meta["provider"] == "mx"
    starts = [datetime.fromisoformat(b["t"]).astimezone(NY) for b in data["bars"]]
    assert starts and all(t.minute == 30 and 9 <= t.hour <= 15 for t in starts)
