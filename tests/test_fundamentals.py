# SPDX-License-Identifier: AGPL-3.0-or-later
"""Concept map, standardization and the point-in-time store (MD-40, MD-42, MD-44)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from cerno.core.paths import DataDir
from cerno.fundamentals.concept_map import (
    ConceptMap,
    MapFile,
    Statement,
    concept_map,
)
from cerno.fundamentals.standardize import DERIVED, standardize
from cerno.fundamentals.store import (
    View,
    shares_history,
    statement_table,
    write_fundamentals,
    write_overlay,
)
from cerno.plugin_sdk.schemas import FundamentalFact, SharesOutstanding
from cerno.providers.builtin.sec_edgar.parse import classify_period
from cerno.storage import Storage, open_storage

NY = ZoneInfo("America/New_York")
NOW = datetime(2026, 11, 23, 12, tzinfo=UTC)
ISSUER = "iss_0000000001"


def filed(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), time(23, 59, 59), NY).astimezone(UTC)


def fact(
    concept: str,
    value: float,
    end: str,
    start: str | None = None,
    *,
    on: str = "2024-02-01",
    accn: str = "A1",
    form: str = "10-K",
    unit: str = "USD",
) -> FundamentalFact:
    s = date.fromisoformat(start) if start else None
    e = date.fromisoformat(end)
    kind = classify_period(s, e)
    assert kind is not None, (start, end)
    return FundamentalFact(
        concept=concept, value=value, unit=unit, period_type=kind, period_start=s,
        period_end=e, filed_at=filed(on), form=form, accession=accn,
    )  # fmt: skip


FY23 = ("2023-12-31", "2023-01-01")


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    yield opened
    opened.close()


def store(storage: Storage, facts: list[FundamentalFact], provider: str = "sec_edgar") -> None:
    write_fundamentals(storage.duck, ISSUER, provider, standardize(facts, concept_map()), [], NOW)


# --- concept map -------------------------------------------------------------------------


def test_bundled_map_is_valid() -> None:
    cmap = concept_map()
    assert len(cmap.items) >= 50
    for statement in Statement:
        assert cmap.statement(statement), statement
    assert cmap.items["gross_profit"].derive is not None


def _map(*items: dict[str, Any]) -> ConceptMap:
    return ConceptMap(MapFile.model_validate({"version": 1, "items": list(items)}))


def item(item_id: str, **kw: Any) -> dict[str, Any]:
    base = {"id": item_id, "label": item_id, "statement": "income", "period": "duration",
            "unit": "USD", "concepts": [f"us-gaap:{item_id.title()}"]}  # fmt: skip
    return {**base, **kw}


def test_bad_maps_are_rejected() -> None:
    with pytest.raises(ValidationError):
        _map(item("a", concepts=["Revenues"]))  # no taxonomy prefix
    with pytest.raises(ValidationError):
        _map(item("a", derive="b * c"))
    with pytest.raises(ValueError, match="duplicate"):
        _map(item("a"), item("a"))
    with pytest.raises(ValueError, match="unknown item"):
        _map(item("a", derive="b - c"))
    with pytest.raises(ValueError, match="mixes"):
        _map(item("a", derive="b - c"), item("b"), item("c", period="instant"))


# --- standardization ---------------------------------------------------------------------


def test_first_listed_concept_wins_per_filing() -> None:
    facts = [
        fact("us-gaap:Revenues", 100, *FY23),
        fact("us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", 90, *FY23),
        # An older filing that only used the narrower tag.
        fact("us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", 80,
             "2022-12-31", "2022-01-01", accn="A0", on="2023-02-01"),
    ]  # fmt: skip
    std = {(s.item, s.accession): s for s in standardize(facts, concept_map())}
    assert std[("revenue", "A1")].value == 100
    assert std[("revenue", "A1")].source == "us-gaap:Revenues"
    assert std[("revenue", "A0")].value == 80


def test_derive_units_and_ttm_columns() -> None:
    facts = [
        fact("us-gaap:Revenues", 100, *FY23),
        fact("us-gaap:CostOfRevenue", 60, *FY23),
        fact("us-gaap:EarningsPerShareDiluted", 1.5, *FY23, unit="USD/shares"),
        fact("us-gaap:EarningsPerShareDiluted", 9.0, *FY23, unit="shares"),  # wrong unit
        # A 10-Q's trailing-twelve-month column is not a fiscal year.
        fact("us-gaap:Revenues", 120, "2024-09-30", "2023-10-01", accn="Q", form="10-Q"),
    ]
    std = {(s.item, s.accession): s for s in standardize(facts, concept_map())}
    gross = std[("gross_profit", "A1")]
    assert (gross.value, gross.source, gross.derived) == (40, DERIVED, True)
    assert std[("eps_diluted", "A1")].value == 1.5
    assert ("revenue", "Q") not in std


# --- point-in-time store -----------------------------------------------------------------


def revenue_cells(storage: Storage, as_of: datetime, view: View = View.ANNUAL) -> Any:
    table = statement_table(storage.duck, ISSUER, concept_map(), Statement.INCOME, view, as_of)
    return table, table.rows["revenue"]


def test_restatements_are_visible_point_in_time(storage: Storage) -> None:
    store(storage, [
        fact("us-gaap:Revenues", 100, *FY23, on="2024-02-01", accn="K23"),
        # Next year's 10-K repeats 2023 as a comparative, restated.
        fact("us-gaap:Revenues", 95, *FY23, on="2025-02-01", accn="K24"),
        fact("us-gaap:Revenues", 130, "2024-12-31", "2024-01-01", on="2025-02-01", accn="K24"),
    ])  # fmt: skip
    table, cells = revenue_cells(storage, NOW)
    assert [p.end for p in table.periods] == [date(2024, 12, 31), date(2023, 12, 31)]
    old = cells[1]
    assert old is not None and (old.value, old.restated) == (95, True)
    assert old.first_filed_at == filed("2024-02-01") and old.filed_at == filed("2025-02-01")

    table, cells = revenue_cells(storage, filed("2024-06-30"))
    assert [p.end for p in table.periods] == [date(2023, 12, 31)]
    assert cells[0] is not None and (cells[0].value, cells[0].restated) == (100, False)
    table, _ = revenue_cells(storage, filed("2024-01-31"))
    assert table.periods == []


def test_quarterly_view_derives_q4_for_flows_only(storage: Storage) -> None:
    quarters = [("2023-03-31", "2023-01-01", 20, "Q1"), ("2023-06-30", "2023-04-01", 25, "Q2"),
                ("2023-09-30", "2023-07-01", 30, "Q3")]  # fmt: skip
    facts = [
        fact("us-gaap:Revenues", v, end, start, accn=a, form="10-Q", on="2023-11-01")
        for end, start, v, a in quarters
    ]
    facts += [
        fact("us-gaap:EarningsPerShareDiluted", 0.2, end, start, accn=a, form="10-Q",
             unit="USD/shares", on="2023-11-01")
        for end, start, _, a in quarters
    ]  # fmt: skip
    facts += [
        fact("us-gaap:Revenues", 100, *FY23),
        fact("us-gaap:EarningsPerShareDiluted", 1.0, *FY23, unit="USD/shares"),
    ]
    store(storage, facts)
    table, cells = revenue_cells(storage, NOW, View.QUARTERLY)
    assert table.periods[0].end == date(2023, 12, 31)
    assert table.periods[0].start == date(2023, 10, 1)
    q4 = cells[0]
    assert q4 is not None and (q4.value, q4.derived) == (25, True)
    assert table.rows["eps_diluted"][0] is None  # per-share values can't be differenced
    # Before the 10-K, there's no Q4 yet.
    table, _ = revenue_cells(storage, filed("2024-01-15"), View.QUARTERLY)
    assert table.periods[0].end == date(2023, 9, 30)


def test_balance_sheet_columns_follow_the_view(storage: Storage) -> None:
    store(storage, [
        fact("us-gaap:Revenues", 100, *FY23),
        fact("us-gaap:Revenues", 30, "2024-03-31", "2024-01-01", accn="Q1", form="10-Q",
             on="2024-05-01"),
        fact("us-gaap:Assets", 500, "2023-12-31"),
        fact("us-gaap:Assets", 520, "2024-03-31", accn="Q1", form="10-Q", on="2024-05-01"),
        fact("us-gaap:Assets", 480, "2023-06-15"),  # an odd date, e.g. a cover-page instant
    ])  # fmt: skip

    def ends(view: View) -> list[date]:
        t = statement_table(storage.duck, ISSUER, concept_map(), Statement.BALANCE, view, NOW)
        assert all(p.start is None for p in t.periods)
        return [p.end for p in t.periods]

    assert ends(View.ANNUAL) == [date(2023, 12, 31)]
    assert ends(View.QUARTERLY) == [date(2024, 3, 31), date(2023, 12, 31)]


def test_refetch_replaces_only_that_provider(storage: Storage) -> None:
    store(storage, [fact("us-gaap:Revenues", 100, *FY23)])
    store(storage, [fact("us-gaap:Revenues", 1, *FY23)], provider="fmp")
    store(storage, [fact("us-gaap:Revenues", 101, *FY23)])
    with storage.duck.cursor() as cur:
        rows = cur.execute(
            "SELECT provider, value FROM fundamental_fact ORDER BY provider"
        ).fetchall()
    assert rows == [("fmp", 1.0), ("sec_edgar", 101.0)]


def test_shares_history_is_point_in_time(storage: Storage) -> None:
    shares = [
        SharesOutstanding(as_of=date(2024, 1, 20), shares=100, filed_at=filed("2024-02-01")),
        SharesOutstanding(as_of=date(2024, 4, 20), shares=98, filed_at=filed("2024-05-01")),
    ]
    write_fundamentals(storage.duck, ISSUER, "sec_edgar", [], shares, NOW)
    assert shares_history(storage.duck, ISSUER, NOW) == [
        (date(2024, 1, 20), 100.0), (date(2024, 4, 20), 98.0),
    ]  # fmt: skip
    assert shares_history(storage.duck, ISSUER, filed("2024-03-01")) == [(date(2024, 1, 20), 100.0)]


# Several filings report revenue for a few fiscal years at random dates; whatever `as_of`
# is, the store must return, per year, exactly the latest value filed by then.
_filings = st.lists(
    st.tuples(
        st.integers(2019, 2022),  # fiscal year
        st.integers(0, 1500),  # days after the year ends that it's filed
        st.integers(1, 1000),  # value
    ),
    min_size=1,
    max_size=12,
)


@settings(
    max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(filings=_filings, as_of_days=st.integers(0, 2600))
def test_pit_never_returns_values_filed_after_as_of(
    storage: Storage, filings: list[tuple[int, int, int]], as_of_days: int
) -> None:
    facts = []
    for n, (year, lag, value) in enumerate(filings):
        on = (date(year, 12, 31) + timedelta(days=1 + lag)).isoformat()
        facts.append(fact("us-gaap:Revenues", value, f"{year}-12-31", f"{year}-01-01",
                          on=on, accn=f"A{n}"))  # fmt: skip
    store(storage, facts)
    cutoff = filed((date(2019, 12, 31) + timedelta(days=as_of_days)).isoformat())
    table, cells = revenue_cells(storage, cutoff)
    latest = {}
    for f in sorted(facts, key=lambda f: (f.filed_at, f.accession or "")):
        if f.filed_at <= cutoff:
            latest[f.period_end] = f.value
    got = {p.end: c for p, c in zip(table.periods, cells, strict=True)}
    assert set(got) == set(latest)
    for end, cell in got.items():
        assert cell is not None and cell.filed_at <= cutoff
        assert cell.value == latest[end]


# --- job and API (demo data) -------------------------------------------------------------


def wait_for(client: TestClient, kind: str) -> dict[str, Any]:
    for _ in range(500):
        jobs = {j["kind"]: j for j in client.get("/api/v1/jobs").json()["data"]}
        if jobs.get(kind, {}).get("finished_at"):
            return jobs[kind]
        client.portal.call(asyncio.sleep, 0.02)  # type: ignore[attr-defined]
    raise AssertionError(f"{kind} did not finish")


def test_demo_bootstrap_fetches_statements_and_serves_them(client: TestClient) -> None:
    client.post("/api/v1/jobs/schedules/sync_universe/run", json={})
    job = wait_for(client, "sync_fundamentals")
    assert job["state"] == "succeeded", job
    assert job["message"].startswith("48 companies updated")  # the demo's S&P members

    body = client.get("/api/v1/fundamentals/AAPL").json()
    data, meta = body["data"], body["meta"]
    assert meta == {**meta, "provider": "demo", "missing_capabilities": []}
    assert (data["symbol"], data["statement"], data["period"]) == ("AAPL", "income", "annual")
    items = {r["item"]: r for r in data["rows"]}
    assert {"revenue", "net_income", "eps_diluted"} <= set(items)
    assert len(data["periods"]) == len(items["revenue"]["values"]) > 3
    assert data["shares_outstanding"]

    early = client.get("/api/v1/fundamentals/AAPL", params={"as_of": "2019-03-31"}).json()
    cutoff = datetime.fromisoformat(early["data"]["as_of"])
    cells = [c for r in early["data"]["rows"] for c in r["values"] if c]
    assert cells and all(datetime.fromisoformat(c["filed_at"]) <= cutoff for c in cells)
    assert early["data"]["periods"][0]["end"] < data["periods"][0]["end"]

    quarterly = client.get(
        "/api/v1/fundamentals/aapl", params={"statement": "cash_flow", "period": "quarterly"}
    ).json()["data"]
    assert quarterly["periods"] and quarterly["rows"]
    assert client.get("/api/v1/fundamentals/NOPE").status_code == 404


# --- job ---------------------------------------------------------------------------------


def seed_universe(storage: Storage) -> None:
    import itertools

    from cerno.jobs.universe import (
        apply_lists,
        apply_plan,
        load_index_state,
        plan_index,
        plan_universe,
    )
    from cerno.plugin_sdk.schemas import SecurityRef
    from cerno.reference.lists import SP500, IndexMember

    n = itertools.count()
    refs = [
        SecurityRef(symbol="AAPL", name="Apple", cik="320193"),
        SecurityRef(symbol="MSFT", name="Microsoft", cik="789019"),
        SecurityRef(symbol="ZZZ", name="Watched Co", cik="1"),
        SecurityRef(symbol="SPY", name="SPDR", cik="884394", security_type="etf"),
    ]
    plan = plan_universe(
        [], refs, mint_issuer=lambda: f"iss_x{next(n)}", mint_security=lambda: f"sec_{next(n)}"
    )
    apply_plan(storage.duck, plan, NOW.date())
    current, active, seen = load_index_state(storage.duck, SP500)
    members = [IndexMember(t, "0000000001", t, None) for t in ("AAPL", "SPY")]
    index = plan_index(members, current=current, active=active, seen_before=seen, today=NOW.date())
    apply_lists(storage.duck, SP500, index, [], NOW.date())


def test_pending_tracks_watched_and_index_members_only(storage: Storage) -> None:
    from cerno.jobs import fundamentals

    seed_universe(storage)
    todo, due = fundamentals.pending(storage.duck, NOW, watched=["ZZZ"])
    assert [c.ticker for c in todo] == ["ZZZ", "AAPL"]  # MSFT isn't tracked; SPY is an ETF
    assert due == 2
    write_fundamentals(storage.duck, todo[0].issuer_id, "", [], [], NOW)  # a remembered miss
    assert fundamentals.pending(storage.duck, NOW + timedelta(days=29), watched=["ZZZ"])[1] == 1
    assert fundamentals.pending(storage.duck, NOW + timedelta(days=31), watched=["ZZZ"])[1] == 2


def test_job_stores_facts_and_skips_without_a_provider(storage: Storage) -> None:
    from types import SimpleNamespace

    from cerno.jobs import builtin
    from cerno.jobs.tracker import JobTracker
    from cerno.plugin_sdk import NotFoundError

    seed_universe(storage)

    class Router:
        async def call(self, capability: Any, request: Any, **kw: Any) -> Any:
            if request.symbol != "AAPL":
                raise NotFoundError("nothing")
            if capability.value == "fundamentals.shares":
                return SimpleNamespace(data=[], provider="sec_edgar")
            return SimpleNamespace(
                data=[fact("us-gaap:Revenues", 100, *FY23)], provider="sec_edgar"
            )

    def run(providers: bool) -> Any:
        layer = SimpleNamespace(
            router=Router(), registry=SimpleNamespace(get=lambda p: object() if providers else None)
        )

        async def go() -> Any:
            handle = await JobTracker().create("sync_fundamentals", "Fundamentals")
            return await builtin.sync_fundamentals(layer, storage).run(handle), handle.info  # type: ignore[arg-type]

        return asyncio.run(go())

    message, info = run(providers=False)
    assert info.state == "skipped"
    assert info.message == "No provider offers XBRL facts; add SEC EDGAR (free)"
    message, info = run(providers=True)
    assert message == "1 company updated · 1 value"
    with storage.duck.cursor() as cur:
        assert cur.execute("SELECT concept, value FROM fundamental_fact").fetchall() == [
            ("revenue", 100.0)
        ]


# --- P1-03c2: year-to-date quarters and the gap-filling overlay ---------------------------


def test_quarters_from_year_to_date_cash_flows(storage: Storage) -> None:
    cfo = "us-gaap:NetCashProvidedByUsedInOperatingActivities"
    store(storage, [
        fact(cfo, 10, "2023-03-31", "2023-01-01", accn="Q1", form="10-Q", on="2023-05-01"),
        fact(cfo, 25, "2023-06-30", "2023-01-01", accn="Q2", form="10-Q", on="2023-08-01"),
        fact(cfo, 45, "2023-09-30", "2023-01-01", accn="Q3", form="10-Q", on="2023-11-01"),
        fact(cfo, 70, *FY23),
    ])  # fmt: skip
    table = statement_table(
        storage.duck, ISSUER, concept_map(), Statement.CASH_FLOW, View.QUARTERLY, NOW
    )
    cells = table.rows["cfo"]
    assert [(p.start, p.end) for p in table.periods] == [
        (date(2023, 10, 1), date(2023, 12, 31)),
        (date(2023, 7, 1), date(2023, 9, 30)),
        (date(2023, 4, 1), date(2023, 6, 30)),
        (date(2023, 1, 1), date(2023, 3, 31)),
    ]
    assert [(c.value, c.derived) for c in cells if c] == [
        (25, True), (20, True), (15, True), (10, False),
    ]  # fmt: skip
    q3 = cells[1]
    assert q3 is not None and q3.filed_at == filed("2023-11-01")  # public with the 9-month 10-Q
    # Point in time: before the 9-month 10-Q, Q3 doesn't exist yet.
    early = statement_table(
        storage.duck, ISSUER, concept_map(), Statement.CASH_FLOW, View.QUARTERLY,
        filed("2023-10-15"),
    )  # fmt: skip
    assert early.periods[0].end == date(2023, 6, 30)


def test_reported_quarters_beat_derived_ones(storage: Storage) -> None:
    cfo = "us-gaap:NetCashProvidedByUsedInOperatingActivities"
    store(storage, [
        fact(cfo, 10, "2023-03-31", "2023-01-01", accn="Q1", form="10-Q"),
        fact(cfo, 25, "2023-06-30", "2023-01-01", accn="Q2", form="10-Q"),
        fact(cfo, 16, "2023-06-30", "2023-04-01", accn="Q2", form="10-Q"),  # reported Q2
    ])  # fmt: skip
    table = statement_table(
        storage.duck, ISSUER, concept_map(), Statement.CASH_FLOW, View.QUARTERLY, NOW
    )
    q2 = table.rows["cfo"][0]
    assert q2 is not None and (q2.value, q2.derived) == (16, False)


def test_filings_win_and_other_providers_fill_gaps(storage: Storage) -> None:
    store(storage, [fact("us-gaap:Revenues", 100, *FY23)])
    # FMP sends no period start; it must still line up with the SEC column by period end.
    fmp = [
        fact("us-gaap:Revenues", 99, "2023-12-31", "2023-01-01", accn="", form="10-K"),
        fact("us-gaap:Revenues", 80, "2022-12-31", "2022-01-01", accn="", form="10-K",
             on="2023-02-01"),
    ]  # fmt: skip
    std = [replace(s, period_start=None, accession=None) for s in standardize(fmp, concept_map())]
    write_overlay(storage.duck, ISSUER, {"fmp": std}, NOW)
    table, cells = revenue_cells(storage, NOW)
    assert [p.end for p in table.periods] == [date(2023, 12, 31), date(2022, 12, 31)]
    assert [(c.value, c.provider) for c in cells if c] == [(100, "sec_edgar"), (80, "fmp")]
    assert table.periods[0].start == date(2023, 1, 1)


def test_overlay_bookkeeping_is_separate(storage: Storage) -> None:
    from cerno.jobs import fundamentals

    seed_universe(storage)
    todo, _ = fundamentals.pending(storage.duck, NOW, watched=["ZZZ"])
    assert fundamentals.overlay_pending(storage.duck, NOW, []) == []
    assert [c.ticker for c in fundamentals.overlay_pending(storage.duck, NOW, ["ZZZ"])] == ["ZZZ"]
    write_overlay(storage.duck, todo[0].issuer_id, {"fmp": []}, NOW)
    assert fundamentals.overlay_pending(storage.duck, NOW, ["ZZZ"]) == []
    # The overlay didn't count as a filings fetch.
    assert [c.ticker for c in fundamentals.pending(storage.duck, NOW, watched=["ZZZ"])[0]] == [
        "ZZZ", "AAPL",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("provider", "quarterly_first", "calls"),
    [("fmp", False, 2), ("alphavantage", True, 1)],
)
def test_overlay_asks_for_quarters_only_when_missing(
    storage: Storage, provider: str, quarterly_first: bool, calls: int
) -> None:
    from types import SimpleNamespace

    from cerno.jobs import fundamentals
    from cerno.jobs.fundamentals import Company

    seen: list[tuple[Any, Any]] = []
    year = fact("us-gaap:Revenues", 100, *FY23, accn="")
    quarter = fact("us-gaap:Revenues", 30, "2023-12-31", "2023-10-01", accn="", form="10-Q")

    class Router:
        async def call(self, capability: Any, request: Any, **kw: Any) -> Any:
            seen.append((request.period, kw["providers"]))
            data = [year, quarter] if quarterly_first or request.period else [year]
            return SimpleNamespace(data=data, provider=provider)

    layer = SimpleNamespace(router=Router())
    stored = asyncio.run(
        fundamentals.overlay_one(layer, storage.duck, Company(ISSUER, "AAPL"), NOW)  # type: ignore[arg-type]
    )
    assert len(seen) == calls and seen[0] == (None, fundamentals.OVERLAY_PROVIDERS)
    assert stored == {provider: 2}


def test_fill_gaps_reports_sources_and_stops_on_budget(storage: Storage) -> None:
    from types import SimpleNamespace

    from cerno.jobs import builtin
    from cerno.providers.builtin.fmp import FmpProvider
    from cerno.providers.router import AllProvidersFailedError, Attempt, Outcome

    seed_universe(storage)
    out_of_budget = False

    class Router:
        async def call(self, capability: Any, request: Any, **kw: Any) -> Any:
            if out_of_budget:
                raise AllProvidersFailedError(capability, [Attempt("fmp", Outcome.NO_BUDGET)])
            return SimpleNamespace(data=[fact("us-gaap:Revenues", 1, *FY23)], provider="fmp")

    fmp = FmpProvider.__new__(FmpProvider)
    layer = SimpleNamespace(router=Router(), registry=SimpleNamespace(get=lambda p: fmp))
    run = builtin._fill_gaps(layer, storage, NOW, ["ZZZ", "AAPL"])  # type: ignore[arg-type]
    assert asyncio.run(run) == "2 watched companies filled in from Financial Modeling Prep"
    later = NOW + timedelta(days=60)
    out_of_budget = True
    assert asyncio.run(builtin._fill_gaps(layer, storage, later, ["ZZZ"])) == ""  # type: ignore[arg-type]
    none = SimpleNamespace(router=Router(), registry=SimpleNamespace(get=lambda p: None))
    assert asyncio.run(builtin._fill_gaps(none, storage, later, ["ZZZ"])) == ""  # type: ignore[arg-type]


def test_overlay_keeps_annual_statements_when_quarters_are_paid_only(storage: Storage) -> None:
    from types import SimpleNamespace

    from cerno.jobs import fundamentals
    from cerno.jobs.fundamentals import Company
    from cerno.providers.router import AllProvidersFailedError, Attempt, Outcome

    class Router:
        async def call(self, capability: Any, request: Any, **kw: Any) -> Any:
            if request.period is not None:  # FMP free plan: "not in your plan"
                raise AllProvidersFailedError(capability, [Attempt("fmp", Outcome.PLAN_RESTRICTED)])
            return SimpleNamespace(data=[fact("us-gaap:Revenues", 1, *FY23)], provider="fmp")

    layer = SimpleNamespace(router=Router())
    stored = asyncio.run(
        fundamentals.overlay_one(layer, storage.duck, Company(ISSUER, "AAPL"), NOW)  # type: ignore[arg-type]
    )
    assert stored == {"fmp": 1}
