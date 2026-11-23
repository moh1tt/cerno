# SPDX-License-Identifier: AGPL-3.0-or-later
"""classify_issuers: who gets looked up first, what gets stored, budget pauses (MD-13)."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cerno.core.paths import DataDir
from cerno.jobs import builtin, classify
from cerno.jobs.tracker import JobTracker
from cerno.jobs.universe import (
    apply_lists,
    apply_plan,
    load_existing,
    load_index_state,
    plan_index,
    plan_universe,
)
from cerno.plugin_sdk import NotFoundError
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import Profile, SecurityRef
from cerno.providers.router import AllProvidersFailedError, Attempt, Outcome
from cerno.reference.lists import SP500, IndexMember
from cerno.reference.taxonomy import Taxonomy, TaxonomyFile, taxonomy
from cerno.storage import Storage, open_storage

NOW = datetime(2026, 11, 23, 12, tzinfo=UTC)
TODAY = date(2026, 11, 23)


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    yield opened
    opened.close()


def seed(storage: Storage, *, sp500: tuple[str, ...] = ()) -> None:
    """AAPL, MSFT, GOOG+GOOGL (one issuer), XOM, ZZZ (no CIK) and the ETF SPY."""
    n = itertools.count()
    refs = [
        SecurityRef(symbol="AAPL", name="Apple", cik="320193"),
        SecurityRef(symbol="MSFT", name="Microsoft", cik="789019"),
        SecurityRef(symbol="GOOGL", name="Alphabet", cik="1652044"),
        SecurityRef(symbol="GOOG", name="Alphabet", cik="1652044"),
        SecurityRef(symbol="XOM", name="Exxon", cik="2115436"),
        SecurityRef(symbol="ZZZ", name="No CIK Co"),
        SecurityRef(symbol="SPY", name="SPDR", cik="884394", security_type="etf"),
    ]
    plan = plan_universe(
        [],
        refs,
        mint_issuer=lambda: f"iss_x{next(n)}",
        mint_security=lambda: f"sec_{next(n)}",
    )
    apply_plan(storage.duck, plan, TODAY)
    current, active, seen = load_index_state(storage.duck, SP500)
    members = [IndexMember(t, "0000000001", t, None) for t in sp500]
    index = plan_index(members, current=current, active=active, seen_before=seen, today=TODAY)
    apply_lists(storage.duck, SP500, index, [], TODAY)


def issuer_of(storage: Storage, ticker: str) -> str:
    return next(e.issuer_id for e in load_existing(storage.duck) if e.ticker == ticker)


def row(storage: Storage, ticker: str) -> tuple[Any, ...]:
    with storage.duck.cursor() as cur:
        found = cur.execute(
            "SELECT sic, country, sector, industry, classified_by, profile_provider, "
            "profiled_at IS NOT NULL FROM issuer WHERE id = ?",
            [issuer_of(storage, ticker)],
        ).fetchone()
    assert found is not None
    return tuple(found)


def test_pending_puts_watched_then_index_members_first(storage: Storage) -> None:
    seed(storage, sp500=("XOM",))
    todo, due = classify.pending(storage.duck, NOW, watched=["MSFT"])
    tickers = [p.ticker for p in todo]
    assert tickers[:2] == ["MSFT", "XOM"]
    assert "SPY" not in tickers  # ETF-only issuers have no SIC to find
    assert "GOOG" in tickers and "GOOGL" not in tickers  # one lookup per company
    assert due == len(todo) == 5

    limited, due = classify.pending(storage.duck, NOW, limit=2)
    assert len(limited) == 2 and due == 5


def test_profiles_go_stale_after_90_days(storage: Storage) -> None:
    seed(storage)
    everyone = [p.issuer_id for p in classify.pending(storage.duck, NOW)[0]]
    classify.mark_profiled(storage.duck, everyone, "sec_edgar", NOW)
    assert classify.pending(storage.duck, NOW + timedelta(days=89))[1] == 0
    assert classify.pending(storage.duck, NOW + timedelta(days=91))[1] == 5


def test_write_profiles_classifies_and_keeps_known_sic(storage: Storage) -> None:
    seed(storage)
    tax = taxonomy()
    aapl, googl = issuer_of(storage, "AAPL"), issuer_of(storage, "GOOGL")
    classify.write_profiles(
        storage.duck,
        [
            classify.Profiled(aapl, "3571", "US", "sec_edgar"),
            classify.Profiled(googl, "7370", "US", "sec_edgar"),
        ],
        tax,
        NOW,
    )
    assert row(storage, "AAPL") == (
        "3571",
        "US",
        "technology",
        "computer_hardware",
        "sic",
        "sec_edgar",
        True,
    )
    assert row(storage, "GOOG")[2:5] == ("communications", "interactive_media", "override")

    # A fallback provider without SIC keeps the stored code and classification.
    classify.write_profiles(storage.duck, [classify.Profiled(aapl, None, None, "fmp")], tax, NOW)
    assert row(storage, "AAPL")[:5] == ("3571", "US", "technology", "computer_hardware", "sic")


def test_taxonomy_changes_apply_without_refetching(storage: Storage) -> None:
    seed(storage)
    aapl = issuer_of(storage, "AAPL")
    classify.write_profiles(
        storage.duck, [classify.Profiled(aapl, "3571", "US", "sec_edgar")], taxonomy(), NOW
    )
    moved = Taxonomy(
        TaxonomyFile.model_validate(
            {
                "version": 2,
                "sectors": [
                    {
                        "id": "tech",
                        "name": "Tech",
                        "industries": [{"id": "devices", "name": "Devices", "sic": ["3571"]}],
                    }
                ],
            }
        ),
        {},
    )
    issuers = classify.load_for_reclassify(storage.duck)
    assert [i[0] for i in issuers] == [aapl]  # only profiled issuers
    assert classify.write_classes(storage.duck, classify.reclassify(moved, issuers)) == 1
    assert row(storage, "AAPL")[2:5] == ("tech", "devices", "sic")
    assert classify.write_classes(storage.duck, classify.reclassify(moved, issuers)) == 0


class FakeRouter:
    """Answers profiles from a table; can be out of budget for a while."""

    def __init__(self, sics: dict[str, str]) -> None:
        self.sics = sics
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.out_of_budget = 0
        self.wait = timedelta(seconds=0)
        self.last_failure: dict[str, Any] = {}

    async def call(self, capability: Capability, request: Any, **kw: Any) -> Any:
        self.calls.append((request.symbol, kw["providers"]))
        if self.out_of_budget:
            self.out_of_budget -= 1
            raise AllProvidersFailedError(capability, [Attempt("sec_edgar", Outcome.NO_BUDGET)])
        if request.symbol not in self.sics:
            raise NotFoundError("no such company")
        profile = Profile(symbol=request.symbol, name="x", sic=self.sics[request.symbol])
        return SimpleNamespace(data=profile, provider="sec_edgar")

    def budget_wait(self, error: AllProvidersFailedError) -> timedelta | None:
        return self.wait


def run_job(storage: Storage, router: FakeRouter, *, providers: bool = True) -> tuple[str, Any]:
    layer = SimpleNamespace(
        router=router,
        registry=SimpleNamespace(get=lambda pid: object() if providers else None),
    )

    async def go() -> tuple[str, Any]:
        tracker = JobTracker()
        handle = await tracker.create("classify_issuers", "Sectors & industries")
        message = await builtin.classify_issuers(layer, storage).run(handle)  # type: ignore[arg-type]
        return message, handle.info

    return asyncio.run(go())


def test_job_looks_up_classifies_and_remembers_misses(storage: Storage) -> None:
    seed(storage)
    router = FakeRouter({"AAPL": "3571", "MSFT": "7372", "GOOG": "7370", "XOM": "2911"})
    message, info = run_job(storage, router)
    assert message == "5 companies looked up"
    assert info.unit == "companies" and info.done == 5
    assert all(p == classify.SIC_PROVIDERS for _, p in router.calls)
    assert row(storage, "MSFT")[3] == "software"
    assert row(storage, "XOM")[3] == "oil_gas_integrated"  # CIK override
    assert row(storage, "ZZZ")[:5] == (None, None, None, None, None)
    assert row(storage, "ZZZ")[6] is True  # not found: not asked again until stale

    again, _ = run_job(storage, router)
    assert again == "0 companies looked up" and len(router.calls) == 5


def test_job_waits_out_short_budget_pauses_and_stops_on_long_ones(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(storage)
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(builtin.asyncio, "sleep", fake_sleep)
    router = FakeRouter({"AAPL": "3571", "MSFT": "7372", "GOOG": "7370", "XOM": "2911"})
    router.out_of_budget, router.wait = 2, timedelta(seconds=1)
    message, _ = run_job(storage, router)
    assert message == "5 companies looked up" and len(slept) == 2

    later = datetime.now(UTC) + timedelta(days=200)  # everyone is due again
    monkeypatch.setattr(builtin, "datetime", SimpleNamespace(now=lambda tz=None: later))
    router.out_of_budget, router.wait = 99, timedelta(hours=1)
    message, _ = run_job(storage, router)
    assert message == (
        "0 companies looked up · 5 left for later runs · "
        "stopped: request budget used up; continues on the next run"
    )


def test_job_skips_without_a_sic_provider(storage: Storage) -> None:
    seed(storage)
    message, info = run_job(storage, FakeRouter({}), providers=False)
    assert message == "" and info.state == "skipped"
    assert info.message == "No provider offers SIC codes; add SEC EDGAR (free)"


def test_demo_bootstrap_classifies_after_the_universe(client: TestClient) -> None:
    client.post("/api/v1/jobs/schedules/sync_universe/run", json={})
    for _ in range(300):
        jobs = {j["kind"]: j for j in client.get("/api/v1/jobs").json()["data"]}
        done = jobs.get("classify_issuers", {}).get("finished_at")
        if done:
            break
        client.portal.call(asyncio.sleep, 0.02)  # type: ignore[attr-defined]
    job = jobs["classify_issuers"]
    assert job["state"] == "succeeded", job
    assert job["message"] == "50 companies looked up"
    data = {d["id"]: d for d in client.get("/api/v1/datasets").json()["data"]}
    health = data["classification"]
    assert health["status"] == "ok" and health["providers"] == [{"provider": "demo", "rows": 50}]
    assert health["checks"][0]["failed"] == 0
    duck = client.app.state.storage.duck  # type: ignore[attr-defined]
    with duck.cursor() as cur:
        sectors = cur.execute("SELECT count(DISTINCT sector) FROM issuer").fetchone()
        etfs = cur.execute("SELECT count(*) FROM security WHERE type = 'etf'").fetchone()
    assert sectors == (11,)  # the demo set spans every sector
    assert etfs == (0,)  # no real ETFs in the closed demo world
