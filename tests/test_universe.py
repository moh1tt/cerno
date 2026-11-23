# SPDX-License-Identifier: AGPL-3.0-or-later
"""sync_universe: issuer/security identity, renames, delistings (MD-10, MD-11, MD-12)."""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from cerno.core.paths import DataDir
from cerno.jobs.universe import (
    NULL,
    Existing,
    apply_plan,
    issuer_id_for_cik,
    load_existing,
    plan_universe,
)
from cerno.plugin_sdk.schemas import SecurityRef
from cerno.storage import open_storage
from cerno.storage.duck import DuckDB

D1, D2 = date(2026, 11, 20), date(2026, 11, 23)


def ref(symbol: str, cik: str | None = "1", name: str = "Co", **kw: Any) -> SecurityRef:
    return SecurityRef(symbol=symbol, name=name, cik=cik, **kw)


def minting() -> dict[str, Any]:
    n = itertools.count(1)
    return {"mint_security": lambda: f"sec_{next(n)}", "mint_issuer": lambda: f"iss_x{next(n)}"}


def test_share_classes_share_one_issuer() -> None:
    plan = plan_universe(
        [], [ref("GOOGL", "1652044"), ref("GOOG", "1652044"), ref("AAPL", "320193")], **minting()
    )
    assert {i.id for i in plan.issuers} == {"iss_0001652044", "iss_0000320193"}
    by_ticker = {s.ticker: s for s in plan.upserts}
    assert by_ticker["GOOG"].issuer_id == by_ticker["GOOGL"].issuer_id == "iss_0001652044"
    assert by_ticker["GOOG"].id != by_ticker["GOOGL"].id
    assert len(plan.added) == 3 and not plan.delisted  # fmt: skip


def test_ticker_change_keeps_the_security() -> None:
    fb = Existing("sec_fb", issuer_id_for_cik("1326801"), "FB", True)
    plan = plan_universe([fb], [ref("META", "1326801")], **minting())
    assert plan.renamed == [("sec_fb", "FB", "META")]
    assert [(s.id, s.ticker) for s in plan.upserts] == [("sec_fb", "META")]
    assert not plan.added and not plan.delisted


def test_ambiguous_changes_delist_and_add() -> None:
    iss = issuer_id_for_cik("9")
    old = [Existing("s1", iss, "AA", True), Existing("s2", iss, "BB", True)]
    feed = [ref("CC", "9"), ref("DD", "9")] + [ref(f"X{i}", str(100 + i)) for i in range(20)]
    plan = plan_universe(old, feed, **minting())
    assert not plan.renamed and set(plan.delisted) == {"s1", "s2"}
    assert {s.ticker for s in plan.upserts} >= {"CC", "DD"}


def test_reused_ticker_goes_to_the_new_company() -> None:
    old = [Existing("s_old", issuer_id_for_cik("5"), "XYZ", True)]
    feed = [ref("XYZ", "6")] + [ref(f"T{i}", str(100 + i)) for i in range(5)]
    plan = plan_universe(old, feed, **minting())
    xyz = next(s for s in plan.upserts if s.ticker == "XYZ")
    assert xyz.issuer_id == issuer_id_for_cik("6") and xyz.id != "s_old"
    assert plan.delisted == ["s_old"]


def test_relisting_reactivates_and_no_cik_reuses_issuer() -> None:
    old = [
        Existing("s1", issuer_id_for_cik("1"), "AAA", False),
        Existing("s2", "iss_xabc", "ETFX", True),
    ]
    plan = plan_universe(old, [ref("AAA", "1"), ref("ETFX", None)], **minting())
    assert {(s.id, s.issuer_id) for s in plan.upserts} == {
        ("s1", issuer_id_for_cik("1")),
        ("s2", "iss_xabc"),
    }
    assert not plan.added


def test_partial_list_never_delists_the_market() -> None:
    old = [Existing(f"s{i}", issuer_id_for_cik(str(i)), f"T{i}", True) for i in range(1, 101)]
    plan = plan_universe(old, [ref("T1", "1"), ref("T2", "2")], **minting())
    assert not plan.delisted and plan.delisting_skipped == 98
    assert "list looked partial" in plan.summary(2)


tickers = st.lists(
    st.tuples(st.sampled_from("ABCDEFGHJK"), st.integers(1, 6)),
    min_size=1,
    max_size=20,
    unique_by=lambda t: t[0],
)


@settings(max_examples=60)
@given(tickers)
def test_rerunning_the_same_list_changes_nothing(rows: list[tuple[str, int]]) -> None:
    feed = [ref(symbol, str(cik)) for symbol, cik in rows]
    first = plan_universe([], feed, **minting())
    existing = [Existing(s.id, s.issuer_id, s.ticker, True) for s in first.upserts]
    again = plan_universe(existing, feed, **minting())
    assert not (again.added or again.renamed or again.delisted)
    assert sorted((s.id, s.ticker) for s in again.upserts) == sorted(
        (s.id, s.ticker) for s in first.upserts
    )


def _history(duck: DuckDB) -> list[tuple[Any, ...]]:
    with duck.cursor() as cur:
        return cur.execute(
            "SELECT s.id, h.ticker, h.valid_from, h.valid_to FROM ticker_history h "
            "JOIN security s ON s.id = h.security_id ORDER BY h.valid_from, h.ticker"
        ).fetchall()


def test_apply_writes_issuers_securities_and_ticker_history(client: TestClient) -> None:
    duck: DuckDB = client.app.state.storage.duck  # type: ignore[attr-defined]
    feed = [ref("FB", "1326801", "Facebook"), ref("GOOG", "1652044"), ref("GOOGL", "1652044")]
    apply_plan(duck, plan_universe(load_existing(duck), feed, **minting()), D1)
    with duck.cursor() as cur:
        assert cur.execute("SELECT count(*) FROM issuer").fetchone() == (2,)
        assert cur.execute("SELECT count(*) FROM security WHERE active").fetchone() == (3,)
    fb_id = next(e.id for e in load_existing(duck) if e.ticker == "FB")

    renamed = [
        ref("META", "1326801", "Meta Platforms"),
        ref("GOOG", "1652044"),
        ref("GOOGL", "1652044"),
    ]
    apply_plan(duck, plan_universe(load_existing(duck), renamed, **minting()), D2)  # fmt: skip
    assert next(e.id for e in load_existing(duck) if e.ticker == "META") == fb_id
    fb_rows = [r for r in _history(duck) if r[0] == fb_id]
    assert [(r[1], r[2], r[3]) for r in fb_rows] == [("FB", D1, D2), ("META", D2, None)]
    with duck.cursor() as cur:
        assert cur.execute("SELECT name FROM issuer WHERE id = 'iss_0001326801'").fetchone() == (
            "Meta Platforms",
        )

    # 2 of 3 listings looks partial (< 90 %), so GOOGL is kept rather than delisted
    apply_plan(duck, plan_universe(load_existing(duck), renamed[:2], **minting()), D2)
    assert sum(e.active for e in load_existing(duck)) == 3


def test_sync_universe_job_uses_the_router(client: TestClient) -> None:
    started = client.post("/api/v1/jobs/schedules/sync_universe/run", json={}).json()
    assert started["kind"] == "sync_universe" and started["dataset"] == "universe"
    for _ in range(200):
        job = next(j for j in client.get("/api/v1/jobs").json()["data"] if j["id"] == started["id"])
        if job["finished_at"]:
            break
        client.portal.call(__import__("asyncio").sleep, 0.02)  # type: ignore[attr-defined]
    assert job["state"] == "succeeded", job
    assert job["message"].endswith("· from Demo data") and "companies" in job["message"]
    universe = next(
        d for d in client.get("/api/v1/datasets").json()["data"] if d["id"] == "universe"
    )
    assert universe["rows"] > 0 and universe["status"] == "ok"


async def test_sync_universe_skips_or_fails_in_plain_words(tmp_path: Path) -> None:
    from cerno.jobs.builtin import sync_universe
    from cerno.jobs.tracker import JobTracker
    from cerno.plugin_sdk.capabilities import Capability
    from cerno.providers.router import (
        AllProvidersFailedError,
        Attempt,
        MissingCapabilityError,
        Outcome,
        ProviderFailure,
    )

    class Router:
        def __init__(self) -> None:
            self.error: Exception = RuntimeError()
            self.last_failure: dict[str, ProviderFailure] = {}

        async def call(self, *args: object, **kwargs: object) -> object:
            raise self.error

    router = Router()
    layer = SimpleNamespace(router=router, registry=SimpleNamespace(get=lambda _id: None))
    storage = open_storage(DataDir(tmp_path / "data"))
    tracker = JobTracker()
    definition = sync_universe(layer, storage)  # type: ignore[arg-type]
    try:
        router.error = MissingCapabilityError(Capability.REFERENCE_UNIVERSE)
        handle = await tracker.create("sync_universe", "Universe")
        await definition.run(handle)
        assert (handle.info.state, handle.info.message) == (
            "skipped",
            "No provider offers a company list",
        )

        attempt = Attempt("sec_edgar", Outcome.AUTH_ERROR)
        router.error = AllProvidersFailedError(Capability.REFERENCE_UNIVERSE, [attempt])
        handle = await tracker.create("sync_universe", "Universe")
        await definition.run(handle)
        assert (handle.info.state, handle.info.message) == ("failed", "No provider answered")

        router.last_failure["sec_edgar"] = ProviderFailure(
            datetime.now(UTC), Outcome.AUTH_ERROR, "SEC EDGAR rejected the key"
        )
        handle = await tracker.create("sync_universe", "Universe")
        await definition.run(handle)
        assert handle.info.message == "SEC EDGAR rejected the key"
    finally:
        storage.close()


# --- core ETFs and index membership (MD-14) ----------------------------------------------


def test_core_etfs_retype_listed_trusts_and_add_the_rest() -> None:
    from cerno.jobs.universe import with_core_etfs
    from cerno.reference.lists import Etf, EtfCategory

    etfs = [
        Etf("SPY", "SPDR S&P 500 ETF Trust", EtfCategory.BROAD_MARKET, None),
        Etf("XLK", "Technology Select Sector SPDR Fund", EtfCategory.SECTOR, "technology"),
    ]
    out = with_core_etfs([ref("spy", "884394", "SPDR S&P 500 ETF TRUST"), ref("AAPL")], etfs)
    by_symbol = {r.symbol.upper(): r for r in out}
    assert by_symbol["SPY"].security_type == "etf" and by_symbol["SPY"].cik == "884394"
    assert by_symbol["XLK"].security_type == "etf" and by_symbol["XLK"].cik is None
    assert by_symbol["AAPL"].security_type is None
    plan = plan_universe([], out, **minting())
    xlk = next(s for s in plan.upserts if s.ticker == "XLK")
    assert xlk.type == "etf" and xlk.issuer_id.startswith("iss_x")


def member(ticker: str, added: date | None = None) -> Any:
    from cerno.reference.lists import IndexMember

    return IndexMember(ticker, "0000000001", ticker, added)


def test_index_plan_adds_removes_and_never_drops_unresolved() -> None:
    from cerno.jobs.universe import plan_index

    plan = plan_index(
        [member("AAA", date(1990, 1, 2)), member("BBB"), member("NEW"), member("ZZZ")],
        current={"s_bbb": "BBB", "s_old": "OLD", "s_ren": "ZZZ"},  # s_ren was renamed to ZZZ
        active={"AAA": "s_aaa", "BBB": "s_bbb", "ZZZ": "s_ren"},
        seen_before=set(),
        today=D2,
    )
    assert plan.added == [("s_aaa", date(1990, 1, 2))]  # listed date when known
    assert plan.removed == ["s_old"]
    assert plan.unmatched == ["NEW"] and plan.members == 4

    again = plan_index(
        [member("AAA", date(1990, 1, 2)), member("FUT", date(2099, 1, 1))],
        current={},
        active={"AAA": "s_aaa", "FUT": "s_fut"},
        seen_before={"s_aaa"},  # left once: back from today, not from its first add date
        today=D2,
    )
    assert again.added == [("s_aaa", D2), ("s_fut", D2)]


def _open_members(duck: DuckDB) -> set[str]:
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT s.ticker FROM index_member m JOIN security s ON s.id = m.security_id "
            "WHERE m.valid_to IS NULL"
        ).fetchall()
    return {str(r[0]) for r in rows}


def _members_on(duck: DuckDB, day: date) -> set[str]:
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT s.ticker FROM index_member m JOIN security s ON s.id = m.security_id "
            "WHERE m.valid_from <= ? AND (m.valid_to IS NULL OR m.valid_to > ?)",
            [day, day],
        ).fetchall()
    return {str(r[0]) for r in rows}


UNIVERSE = [f"T{i}" for i in range(8)]


@settings(max_examples=25, deadline=None)
@given(st.lists(st.sets(st.sampled_from(UNIVERSE)), min_size=1, max_size=6))
def test_membership_as_of_each_day_matches_that_days_list(days: list[set[str]]) -> None:
    """Point in time: replaying daily lists, the members valid on day N are day N's list."""
    import tempfile

    from cerno.jobs.universe import apply_lists, load_index_state, plan_index

    with tempfile.TemporaryDirectory() as tmp:
        storage = open_storage(DataDir(Path(tmp) / "data"))
        try:
            duck = storage.duck
            feed = [ref(t, str(100 + i)) for i, t in enumerate(UNIVERSE)]
            apply_plan(duck, plan_universe([], feed, **minting()), D1)
            start = date(2026, 1, 5)
            for offset, listed in enumerate(days):
                today = date.fromordinal(start.toordinal() + offset)
                current, active, seen = load_index_state(duck, "test")
                plan = plan_index(
                    [member(t) for t in sorted(listed)],
                    current=current,
                    active=active,
                    seen_before=seen,
                    today=today,
                )
                apply_lists(duck, "test", plan, [], today)
                assert _open_members(duck) == listed
            for offset, listed in enumerate(days):
                day = date.fromordinal(start.toordinal() + offset)
                assert _members_on(duck, day) == listed
        finally:
            storage.close()


def test_sync_universe_adds_etfs_and_sp500_outside_demo(tmp_path: Path) -> None:
    import asyncio

    from cerno.jobs.builtin import sync_universe
    from cerno.jobs.tracker import JobTracker

    class Router:
        async def call(self, *args: object, **kwargs: object) -> object:
            refs = [ref("AAPL", "320193", "Apple"), ref("SPY", "884394", "SPDR S&P 500")]
            return SimpleNamespace(data=refs, provider="sec_edgar")

    layer = SimpleNamespace(router=Router(), registry=SimpleNamespace(get=lambda _id: None))
    storage = open_storage(DataDir(tmp_path / "data"))
    launched: list[str] = []

    async def then() -> None:
        launched.append("classify")

    async def go() -> str:
        tracker = JobTracker()
        handle = await tracker.create("sync_universe", "Universe")
        return await sync_universe(layer, storage, then=then).run(handle)  # type: ignore[arg-type]

    try:
        message = asyncio.run(go())
        assert "1 S&P 500 members (502 not found)" in message
        assert message.endswith("from sec_edgar")
        assert launched == ["classify"]
        with storage.duck.cursor() as cur:
            types = dict(cur.execute("SELECT ticker, type FROM security").fetchall())
            tracks = cur.execute("SELECT tracks FROM security WHERE ticker = 'XLK'").fetchone()
        assert types["SPY"] == "etf" and types["XLK"] == "etf" and types["AAPL"] is None
        assert tracks == ("technology",)
        assert _open_members(storage.duck) == {"AAPL"}
    finally:
        storage.close()


_TEXT = st.one_of(
    st.none(),
    st.just(""),
    st.text(
        st.characters(blacklist_categories=("Cs",), blacklist_characters="\x00"), max_size=20
    ).filter(lambda s: s != NULL),
    st.sampled_from(["a,b", 'say "hi"', "two\nlines", "  padded  ", "Société", "\r\n", ","]),
)
_ROWS = st.lists(
    st.tuples(
        _TEXT,
        st.one_of(st.none(), st.dates()),
        st.one_of(st.none(), st.floats(allow_nan=False), st.integers(-(10**15), 10**15)),
        st.one_of(
            st.none(),
            st.datetimes(
                min_value=datetime(1900, 1, 1),
                max_value=datetime(2200, 1, 1),
                timezones=st.sampled_from([UTC, ZoneInfo("America/New_York")]),
            ),
        ),
    ),
    max_size=30,
)


@settings(max_examples=60, deadline=None)
@given(rows=_ROWS)
def test_stage_rows_round_trips_every_value(rows: list[tuple[Any, ...]]) -> None:
    import duckdb

    from cerno.jobs.universe import stage_rows

    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    stage_rows(con, "t", "s VARCHAR, d DATE, x DOUBLE, ts TIMESTAMPTZ", rows)
    got = con.execute(
        # epoch_us(): TIMESTAMPTZ results would need pytz.
        "SELECT s, d, x, epoch_us(ts) FROM t"
    ).fetchall()
    con.close()
    epoch, micro = datetime(1970, 1, 1, tzinfo=UTC), timedelta(microseconds=1)
    want = [
        (s, d, None if x is None else float(x), None if ts is None else (ts - epoch) // micro)
        for s, d, x, ts in rows
    ]
    assert sorted(got, key=repr) == sorted(want, key=repr)
