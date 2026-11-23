# SPDX-License-Identifier: AGPL-3.0-or-later
"""sync_universe: issuer/security identity, renames, delistings (MD-10, MD-11, MD-12)."""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from cerno.core.paths import DataDir
from cerno.jobs.universe import (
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
