# SPDX-License-Identifier: AGPL-3.0-or-later
"""identify_securities: lookup order, stored FIGIs/types, budget stops (MD-10, MD-14)."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from cerno.app.routes_health import app_mode, user_configured
from cerno.core.paths import DataDir
from cerno.jobs import builtin, identify
from cerno.jobs.tracker import JobTracker
from cerno.jobs.universe import (
    apply_lists,
    apply_plan,
    load_existing,
    load_index_state,
    plan_index,
    plan_universe,
)
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import SecurityIdentifiers, SecurityRef
from cerno.providers.builtin.demo import DemoProvider
from cerno.providers.builtin.fred import FredProvider
from cerno.providers.builtin.openfigi import OpenFigiProvider
from cerno.providers.builtin.sec_edgar import SecEdgarProvider
from cerno.providers.router import AllProvidersFailedError, Attempt, Outcome
from cerno.reference.lists import SP500, IndexMember
from cerno.storage import Storage, open_storage

NOW = datetime(2026, 11, 23, 12, tzinfo=UTC)
TODAY = date(2026, 11, 23)
TICKERS = ("AAPL", "TSM", "BRK-B", "SPY", "ZZZQ")


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    yield opened
    opened.close()


def refs(**types: str) -> list[SecurityRef]:
    return [
        SecurityRef(symbol=t, name=t, cik=str(i + 1), security_type=types.get(t))
        for i, t in enumerate(TICKERS)
    ]


def seed(storage: Storage, *, sp500: tuple[str, ...] = ()) -> None:
    n = itertools.count()
    plan = plan_universe(
        [],
        refs(SPY="etf"),
        mint_issuer=lambda: f"iss_x{next(n)}",
        mint_security=lambda: f"sec_{next(n)}",
    )
    apply_plan(storage.duck, plan, TODAY)
    current, active, seen = load_index_state(storage.duck, SP500)
    members = [IndexMember(t, "0000000001", t, None) for t in sp500]
    index = plan_index(members, current=current, active=active, seen_before=seen, today=TODAY)
    apply_lists(storage.duck, SP500, index, [], TODAY)


def sec_id(storage: Storage, ticker: str) -> str:
    return next(e.id for e in load_existing(storage.duck) if e.ticker == ticker)


def row(storage: Storage, ticker: str) -> tuple[Any, ...]:
    with storage.duck.cursor() as cur:
        found = cur.execute(
            "SELECT figi, share_class_figi, type, identifier_provider, identified_at IS NOT NULL "
            "FROM security WHERE id = ?",
            [sec_id(storage, ticker)],
        ).fetchone()
    assert found is not None
    return tuple(found)


def test_pending_puts_watched_then_index_members_and_etfs_first(storage: Storage) -> None:
    seed(storage, sp500=("TSM",))
    todo, due = identify.pending(storage.duck, NOW, watched=["ZZZQ"])
    assert [t.ticker for t in todo] == ["ZZZQ", "SPY", "TSM", "AAPL", "BRK-B"]
    assert due == 5
    limited, due = identify.pending(storage.duck, NOW, limit=2)
    assert len(limited) == 2 and due == 5


def test_write_identifiers_and_staleness(storage: Storage) -> None:
    seed(storage)
    tsm, aapl, gone = sec_id(storage, "TSM"), sec_id(storage, "AAPL"), sec_id(storage, "ZZZQ")
    identify.write_identifiers(
        storage.duck,
        [
            identify.Identified(tsm, "BBG1", "BBG2", "adr"),
            identify.Identified(aapl, "BBG3", None, None),
        ],
        [gone],
        "openfigi",
        NOW,
    )
    assert row(storage, "TSM") == ("BBG1", "BBG2", "adr", "openfigi", True)
    assert row(storage, "AAPL")[2] is None  # unknown type keeps the stored one
    assert row(storage, "ZZZQ") == (None, None, None, None, True)  # miss: checked, not found
    assert identify.pending(storage.duck, NOW + timedelta(days=179))[1] == 2
    assert identify.pending(storage.duck, NOW + timedelta(days=181))[1] == 5


def test_identified_types_survive_the_next_universe_sync(storage: Storage) -> None:
    seed(storage)
    tsm = sec_id(storage, "TSM")
    identify.write_identifiers(
        storage.duck, [identify.Identified(tsm, "BBG1", None, "adr")], [], "openfigi", NOW
    )
    # A universe provider that calls every listing "common" can't undo the ADR flag...
    plan = plan_universe(load_existing(storage.duck), refs(TSM="common", AAPL="common"))
    apply_plan(storage.duck, plan, TODAY)
    assert row(storage, "TSM")[2] == "adr"
    assert row(storage, "AAPL")[2] == "common"  # ...but still types unidentified listings


class FakeRouter:
    """Answers identifiers from a table; can be out of budget for a while."""

    def __init__(self, known: dict[str, str | None]) -> None:
        self.known = known
        self.calls: list[tuple[list[str], tuple[str, ...]]] = []
        self.out_of_budget = 0
        self.wait = timedelta(seconds=0)
        self.last_failure: dict[str, Any] = {}

    async def call(self, capability: Capability, request: Any, **kw: Any) -> Any:
        self.calls.append((list(request.symbols), kw["providers"]))
        if self.out_of_budget:
            self.out_of_budget -= 1
            raise AllProvidersFailedError(capability, [Attempt("openfigi", Outcome.NO_BUDGET)])
        data = [
            SecurityIdentifiers(symbol=s, figi=f"BBG_{s}", security_type=self.known[s])
            for s in request.symbols
            if s in self.known
        ]
        return SimpleNamespace(data=data, provider="openfigi")

    def budget_wait(self, error: AllProvidersFailedError) -> timedelta | None:
        return self.wait


def run_job(
    storage: Storage, router: FakeRouter, instances: dict[str, object] | None = None
) -> tuple[str, Any]:
    instances = (
        {"openfigi": OpenFigiProvider.__new__(OpenFigiProvider),
         "sec_edgar": SecEdgarProvider.__new__(SecEdgarProvider)}
        if instances is None else instances
    )  # fmt: skip
    layer = SimpleNamespace(
        router=router,
        registry=SimpleNamespace(instances=instances, get=instances.get),
    )

    async def go() -> tuple[str, Any]:
        tracker = JobTracker()
        handle = await tracker.create("identify_securities", "FIGIs & security types")
        message = await builtin.identify_securities(layer, storage).run(handle)  # type: ignore[arg-type]
        return message, handle.info

    return asyncio.run(go())


KNOWN: dict[str, str | None] = {"AAPL": "common", "TSM": "adr", "BRK-B": "common", "SPY": "etf"}


def test_job_batches_stores_and_counts_adrs(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(storage)
    monkeypatch.setattr(identify, "BATCH", 2)
    router = FakeRouter(KNOWN)
    message, info = run_job(storage, router)
    assert message == "5 listings checked · 1 ADR"
    assert info.unit == "listings" and info.done == 5
    assert [len(symbols) for symbols, _ in router.calls] == [2, 2, 1]
    assert all(p == identify.PROVIDERS for _, p in router.calls)
    assert row(storage, "TSM")[:3] == ("BBG_TSM", None, "adr")
    assert row(storage, "ZZZQ")[4] is True

    again, _ = run_job(storage, router)
    assert again == "0 listings checked" and len(router.calls) == 3


def test_job_stops_on_long_budget_pauses(storage: Storage, monkeypatch: pytest.MonkeyPatch) -> None:
    seed(storage)
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(builtin.asyncio, "sleep", fake_sleep)
    router = FakeRouter(KNOWN)
    router.out_of_budget, router.wait = 1, timedelta(seconds=2)
    message, _ = run_job(storage, router)
    assert message == "5 listings checked · 1 ADR" and len(slept) == 1

    later = datetime.now(UTC) + timedelta(days=400)
    monkeypatch.setattr(builtin, "datetime", SimpleNamespace(now=lambda tz=None: later))
    router.out_of_budget, router.wait = 99, timedelta(hours=1)
    message, _ = run_job(storage, router)
    assert message == (
        "0 listings checked · 5 left for later runs · "
        "stopped: request budget used up; continues on the next run"
    )


def test_job_skips_without_openfigi_or_on_demo_data(storage: Storage) -> None:
    seed(storage)
    router = FakeRouter(KNOWN)
    _, info = run_job(storage, router, instances={"sec_edgar": object()})
    assert info.state == "skipped"
    assert info.message == "No provider offers FIGIs; enable OpenFIGI (free, no key)"
    demo_only = {
        "openfigi": OpenFigiProvider.__new__(OpenFigiProvider),
        "demo": DemoProvider.__new__(DemoProvider),
    }
    _, info = run_job(storage, router, instances=demo_only)
    assert info.state == "skipped" and router.calls == []  # demo stays offline


def test_keyless_providers_keep_demo_mode() -> None:
    def layer(*classes: type) -> Any:
        instances = {c.id: c.__new__(c) for c in classes}
        return SimpleNamespace(registry=SimpleNamespace(instances=instances))

    keyless = layer(DemoProvider, OpenFigiProvider, SecEdgarProvider)
    assert app_mode(keyless) == "demo"
    assert user_configured(keyless) == ["sec_edgar"]  # OpenFIGI has nothing to set up
    assert app_mode(layer(DemoProvider, FredProvider)) == "live"
