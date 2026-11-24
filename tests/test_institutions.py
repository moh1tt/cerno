# SPDX-License-Identifier: AGPL-3.0-or-later
"""Institutional holders (P1-07c, EQ-70): SEC 13F data sets, CUSIP mapping, point-in-time
positions, the opt-in job and the API. Fixtures are synthetic (invented managers and CUSIPs).
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from cerno.core.paths import DataDir
from cerno.institutions import store as f13
from cerno.jobs import builtin
from cerno.plugin_sdk import Capability, NotFoundError, ProviderContext
from cerno.plugin_sdk.schemas import (
    CusipMatch,
    Form13FBatch,
    Form13FDataset,
    Form13FFiling,
    Form13FHolding,
    Form13FHoldingsRequest,
)
from cerno.providers.builtin.openfigi.provider import from_openfigi, parse_cusips
from cerno.providers.builtin.sec_edgar import SecEdgarConfig, SecEdgarProvider, form13f
from cerno.providers.router import AllProvidersFailedError, Attempt, Outcome
from cerno.quant import institutions as qi
from cerno.storage import Storage, open_storage

SYNTHETIC = Path(__file__).parent / "fixtures" / "synthetic"


def _fixtures() -> ModuleType:
    sys.path.insert(0, str(SYNTHETIC))  # the generator imports its sibling `cassette`
    try:
        spec = importlib.util.spec_from_file_location("sec_13f_fixture", SYNTHETIC / "sec_13f.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(SYNTHETIC))


FIX = _fixtures()
Q2 = date(2026, 6, 30)
Q1 = date(2026, 3, 31)
JUN_AUG = Form13FDataset(
    id="01jun2026-31aug2026", label="Jun-Aug 2026", filed_from=date(2026, 6, 1),
    filed_to=date(2026, 8, 31),
)  # fmt: skip
MAR_MAY = Form13FDataset(
    id="01mar2026-31may2026", label="Mar-May 2026", filed_from=date(2026, 3, 1),
    filed_to=date(2026, 5, 31),
)  # fmt: skip
LATER = datetime(2026, 11, 1, tzinfo=UTC)


# --- parsing SEC's files ------------------------------------------------------------------


def test_listing_reads_both_naming_schemes_newest_first() -> None:
    listed = form13f.parse_listing(FIX.listing_html())
    assert [x.dataset.id for x in listed] == [FIX.NEWEST, FIX.OLDER, "2023q4"]
    newest = listed[0].dataset
    assert (newest.filed_from, newest.filed_to) == (date(2026, 6, 1), date(2026, 8, 31))
    assert newest.size_bytes == 96_050_000
    assert listed[0].path.endswith(f"{FIX.NEWEST}_form13f.zip")
    q4 = listed[2].dataset
    assert (q4.filed_from, q4.filed_to) == (date(2023, 10, 1), date(2023, 12, 31))


def test_parse_day_accepts_both_formats() -> None:
    assert form13f.parse_day("14-AUG-2026") == form13f.parse_day("14aug2026") == date(2026, 8, 14)
    with pytest.raises(ValueError):
        form13f.parse_day("2026-08-14")


def _read(tmp_path: Path, data: bytes) -> list[Form13FBatch]:
    path = tmp_path / "x.zip"
    path.write_bytes(data)
    return list(form13f.batches(path))


def test_batches_keep_share_positions_of_holdings_reports(tmp_path: Path) -> None:
    first, *rest = _read(tmp_path, FIX.zip_bytes())
    filings = {f.accession: f for f in first.filings}
    assert set(filings) == {
        "0000000001-26-000001",
        "0000000002-26-000001",
        "0000000002-26-000002",
    }  # fmt: skip  (13F-NT dropped)
    amendment = filings["0000000002-26-000002"]
    assert amendment.amendment_type == "new_holdings" and amendment.form == "13F-HR/A"
    assert filings["0000000001-26-000001"].filer_cik == "1"
    assert filings["0000000001-26-000001"].filer_name == "SYNTHETIC CAPITAL LLC"
    assert filings["0000000001-26-000001"].filed_at == datetime(2026, 8, 2, 3, 59, 59, tzinfo=UTC)
    holdings = [h for b in rest for h in b.holdings]
    # Two share lines for manager 1 (sole + defined), no CALL option, no bond (PRN).
    assert [(h.accession[-8:], h.cusip, h.shares) for h in holdings] == [
        ("6-000001", "S00000AA1", 10_000),
        ("6-000001", "S00000AA1", 5_000),
        ("6-000001", "S00000AA1", 4_000),
        ("6-000002", "S00000BB2", 600),
    ]
    assert holdings[2].figi == "BBG000SYNAAP" and holdings[0].figi is None
    assert holdings[0].value_usd == 2_000_000  # dollars since 2023


def test_values_before_2023_were_in_thousands(tmp_path: Path) -> None:
    sub = [FIX.SUBMISSION[0], ("A-1", "14-NOV-2022", "13F-HR", "9", "30-SEP-2022")]
    cover = [FIX.COVERPAGE[0], ("A-1", "30-SEP-2022", "", "", "", "OLD MGR", "13F HOLDINGS")]
    info = [FIX.INFOTABLE[0], ("A-1", "1", "X", "COM", "S00000AA1", "", "123", "10", "SH", "",
                               "SOLE", "", "10", "0", "0")]  # fmt: skip
    batches = _read(tmp_path, FIX.zip_bytes(sub, cover, info))
    assert batches[1].holdings[0].value_usd == 123_000


def test_bad_zip_is_a_provider_error(tmp_path: Path) -> None:
    from cerno.plugin_sdk import ProviderError

    with pytest.raises(ProviderError):
        _read(tmp_path, b"not a zip")


def test_holdings_stream_removes_its_temporary_file(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[Path] = []
    real = form13f.batches

    def spy(path: Path) -> Any:
        created.append(path)
        return real(path)

    monkeypatch.setattr(form13f, "batches", spy)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".zip"):
            return httpx.Response(200, content=FIX.zip_bytes())
        return httpx.Response(200, text=FIX.listing_html())

    async def run() -> list[Form13FBatch]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            provider = SecEdgarProvider(SecEdgarConfig(user_agent="t t@example.com"),
                                        ProviderContext(http=http))  # fmt: skip
            stream = provider.ownership_13f_holdings(Form13FHoldingsRequest(dataset_id=FIX.NEWEST))
            first = [await anext(stream)]
            await stream.aclose()  # stop early: the file must still go
            return first

    assert asyncio.run(run())[0].filings
    assert created and not created[0].exists()

    async def unknown() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            provider = SecEdgarProvider(SecEdgarConfig(user_agent="t t@example.com"),
                                        ProviderContext(http=http))  # fmt: skip
            async for _ in provider.ownership_13f_holdings(
                Form13FHoldingsRequest(dataset_id="01jan1999-31mar1999")
            ):
                pass

    with pytest.raises(NotFoundError):
        asyncio.run(unknown())


def test_openfigi_cusip_answers_keep_request_order_and_cerno_tickers() -> None:
    body = [
        {"data": [{"ticker": "BRK/B", "compositeFIGI": "BBG1", "marketSector": "Equity",
                   "securityType2": "Common Stock"}]},
        {"warning": "No identifier found."},
        {"data": [{"ticker": "X", "marketSector": "Corp"}]},  # a bond: not an equity
    ]  # fmt: skip
    assert parse_cusips(["C1", "C2", "C3"], body) == [
        CusipMatch(cusip="C1", symbol="BRK-B", figi="BBG1", security_type="common")
    ]
    assert from_openfigi("bf/b") == "BF-B"


# --- formulas -----------------------------------------------------------------------------


def pos(cik: str, shares: float, name: str | None = None) -> qi.Position:
    return qi.Position(cik, name or f"Manager {cik}", shares, shares * 10)


def test_top_holders_rank_and_classify_changes() -> None:
    latest = {"1": pos("1", 500), "2": pos("2", 300), "3": pos("3", 300, "Aardvark"),
              "4": pos("4", 50)}  # fmt: skip
    previous = {"1": pos("1", 400), "2": pos("2", 300), "4": pos("4", 100), "5": pos("5", 9)}
    top = qi.top_holders(latest, previous, n=3)
    assert [(h.filer_cik, h.status, h.change) for h in top] == [
        ("1", "added", 100.0),
        ("3", "new", 300.0),  # ties by shares → by name
        ("2", "unchanged", 0.0),
    ]
    assert top[0].change_pct == pytest.approx(0.25) and top[1].change_pct is None
    assert qi.status(50, 100) == "reduced"
    assert qi.sold_out(latest, previous) == 1


def test_an_empty_previous_report_is_not_a_new_position() -> None:
    latest = {"1": pos("1", 500), "2": pos("2", 300), "3": pos("3", 100)}
    previous = {"1": pos("1", 400), "8": pos("8", 50), "9": pos("9", 60)}
    # "2" reported other stocks last quarter; "3" filed an empty report. "9" filed an empty
    # report this quarter, so it didn't necessarily sell.
    top = qi.top_holders(latest, previous, reported_before={"1", "2", "8", "9"})
    assert [(h.filer_cik, h.status, h.change_pct) for h in top] == [
        ("1", "added", pytest.approx(0.25)),
        ("2", "new", None),
        ("3", "unreported", None),
    ]
    assert top[2].change == 0.0
    assert qi.new_positions(latest, previous, {"1", "2", "8", "9"}) == 1
    assert qi.sold_out(latest, previous, reported_now={"1", "2", "3", "8"}) == 1


def test_values_reported_in_thousands_are_scaled(storage: Storage) -> None:
    filings = [filing(str(i), str(10 + i), Q2, date(2026, 8, 1)) for i in range(6)]
    holdings = [holding(str(i), 100) for i in range(5)]  # $200 a share
    holdings.append(Form13FHolding(accession="5", cusip="S00000AA1", issuer_name="X",
                                   shares=100, value_usd=20))  # $0.20: in thousands  # fmt: skip
    load(storage, JUN_AUG, filings, holdings)
    with storage.duck.cursor() as cur:
        values = cur.execute("SELECT accession, value_usd FROM f13_holding ORDER BY 1").fetchall()
    assert values == [(str(i), 20_000.0) for i in range(6)]
    f13.finish(storage.duck, JUN_AUG, "sec_edgar", LATER, keep=[JUN_AUG.id])  # idempotent
    with storage.duck.cursor() as cur:
        assert cur.execute("SELECT max(value_usd) FROM f13_holding").fetchone() == (20_000.0,)


def test_reporters_are_managers_with_share_positions(storage: Storage) -> None:
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1)),
                            filing("2", "20", Q2, date(2026, 8, 1))],
         [holding("1", 5)])  # fmt: skip
    assert f13.reporters(storage.duck, Q2, LATER) == {"10"}


def test_without_a_previous_quarter_nothing_counts_as_new() -> None:
    (h,) = qi.top_holders({"1": pos("1", 10)}, None)
    assert (h.status, h.change, h.change_pct) == ("unchanged", 0.0, None)


def test_ownership_needs_a_share_count() -> None:
    assert qi.ownership(25, 100) == 0.25
    assert qi.ownership(25, None) is None and qi.ownership(25, 0) is None
    assert qi.change(10, None) == 10


# --- storage, point in time ---------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    with opened.duck.cursor() as cur:
        cur.execute("INSERT INTO issuer (id, name) VALUES ('iss_a', 'Synthetic Apple')")
        cur.execute(
            "INSERT INTO security (id, issuer_id, figi, ticker, active) VALUES "
            "('sec_a', 'iss_a', 'BBG000SYNAAP', 'AAPL', true), "
            "('sec_b', 'iss_b', 'BBG000SYNBRK', 'BRK-B', true)"
        )
    yield opened
    opened.close()


def filing(acc: str, cik: str, period: date, filed: date, kind: str | None = None) -> Form13FFiling:
    return Form13FFiling(
        accession=acc, filer_cik=cik, filer_name=f"Manager {cik}",
        form="13F-HR/A" if kind else "13F-HR", period=period,
        filed_at=datetime.combine(filed, datetime.min.time(), UTC) + timedelta(hours=22),
        amendment_type=kind,  # type: ignore[arg-type]
    )  # fmt: skip


def holding(acc: str, shares: float, cusip: str = "S00000AA1") -> Form13FHolding:
    return Form13FHolding(accession=acc, cusip=cusip, issuer_name="SYNTHETIC APPLE INC",
                          shares=shares, value_usd=shares * 200)  # fmt: skip


def load(storage: Storage, dataset: Form13FDataset, filings: list[Form13FFiling],
         holdings: list[Form13FHolding], keep: list[str] | None = None) -> None:  # fmt: skip
    f13.begin(storage.duck, dataset.id)
    f13.write_batch(storage.duck, dataset.id, Form13FBatch(filings=filings))
    f13.write_batch(storage.duck, dataset.id, Form13FBatch(holdings=holdings))
    f13.finish(storage.duck, dataset, "sec_edgar", LATER, keep=keep or [dataset.id])


def test_amendments_replace_or_add_as_they_become_public(storage: Storage) -> None:
    load(storage, JUN_AUG, [
        filing("1", "10", Q2, date(2026, 8, 1)),
        filing("2", "10", Q2, date(2026, 8, 10), "restatement"),
        filing("3", "10", Q2, date(2026, 8, 12), "new_holdings"),
        filing("4", "20", Q2, date(2026, 8, 2)),
    ], [holding("1", 100), holding("2", 150), holding("3", 5), holding("4", 70),
        holding("4", 30)])  # fmt: skip
    f13.record_matches(storage.duck, ["S00000AA1"], [CusipMatch(cusip="S00000AA1",
                       symbol="AAPL", figi="BBG000SYNAAP", security_type="common")],
                       "openfigi", LATER)  # fmt: skip
    shares = lambda cut: {k: p.shares for k, p in f13.positions(  # noqa: E731
        storage.duck, ["sec_a"], Q2, cut).items()}  # fmt: skip
    assert shares(LATER) == {"10": 155.0, "20": 100.0}
    assert shares(datetime(2026, 8, 11, tzinfo=UTC)) == {"10": 150.0, "20": 100.0}
    assert shares(datetime(2026, 8, 5, tzinfo=UTC)) == {"10": 100.0, "20": 100.0}
    assert shares(datetime(2026, 7, 1, tzinfo=UTC)) == {}


def test_quarters_show_once_their_deadline_is_covered(storage: Storage) -> None:
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1))], [holding("1", 1)])
    assert f13.periods(storage.duck, LATER) == [Q2]
    assert f13.periods(storage.duck, datetime(2026, 8, 10, tzinfo=UTC)) == []  # before Aug 14
    # Q1 reports filed late (in Jun-Aug) don't make Q1 complete: its deadline is in Mar-May.
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1)),
                            filing("9", "90", Q1, date(2026, 6, 20))],
         [holding("1", 1), holding("9", 1)])  # fmt: skip
    assert f13.periods(storage.duck, LATER) == [Q2]
    load(storage, MAR_MAY, [filing("8", "80", Q1, date(2026, 5, 1))], [holding("8", 1)],
         keep=[JUN_AUG.id, MAR_MAY.id])  # fmt: skip
    assert f13.periods(storage.duck, LATER) == [Q2, Q1]


def test_old_data_sets_are_dropped_and_links_survive(storage: Storage) -> None:
    load(storage, MAR_MAY, [filing("8", "80", Q1, date(2026, 5, 1))], [holding("8", 1)])
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1))],
         [holding("1", 1, "S00000BB2")], keep=[JUN_AUG.id])  # fmt: skip
    assert [d.id for d in f13.loaded(storage.duck)] == [JUN_AUG.id]
    with storage.duck.cursor() as cur:
        for table in ("f13_filing", "f13_holding"):
            found = cur.execute(f"SELECT count(*) FROM {table} WHERE accession = '8'").fetchone()
            assert found == (0,)


def test_securities_added_later_are_linked(storage: Storage) -> None:
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1))], [holding("1", 5)])
    # Looked up before the security exists: mapped (with a FIGI) but not linked.
    f13.record_matches(storage.duck, ["S00000AA1"], [CusipMatch(cusip="S00000AA1",
                       symbol="NEWCO", figi="BBG000NEWCO", security_type="common")],
                       "openfigi", LATER)  # fmt: skip
    with storage.duck.cursor() as cur:  # joins the universe later, FIGI not looked up yet
        cur.execute("INSERT INTO security (id, issuer_id, ticker, active) "
                    "VALUES ('sec_n', 'iss_n', 'NEWCO', true)")  # fmt: skip
    assert f13.securities(storage.duck, "iss_n") == []
    f13.link(storage.duck)
    assert f13.securities(storage.duck, "iss_n") == ["sec_n"]


def test_a_reused_ticker_with_another_figi_is_not_linked(storage: Storage) -> None:
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1))], [holding("1", 5)])
    f13.record_matches(storage.duck, ["S00000AA1"], [CusipMatch(cusip="S00000AA1",
                       symbol="AAPL", figi="BBG000OTHER", security_type="common")],
                       "openfigi", LATER)  # fmt: skip
    assert f13.securities(storage.duck, "iss_a") == []  # sec_a's FIGI is BBG000SYNAAP


def test_cusips_link_by_reported_figi_or_lookup_and_unknowns_wait(storage: Storage) -> None:
    load(storage, JUN_AUG, [filing("1", "10", Q2, date(2026, 8, 1))], [
        Form13FHolding(accession="1", cusip="S00000AA1", figi="BBG000SYNAAP",
                       issuer_name="SYNTHETIC APPLE", shares=1, value_usd=9),
        holding("1", 1, "S00000BB2"), holding("1", 1, "S00000ZZ9"),
    ])  # fmt: skip
    assert f13.securities(storage.duck, "iss_a") == ["sec_a"]  # FIGI given in the report
    todo, due = f13.pending(storage.duck, LATER, 10)
    assert sorted(todo) == ["S00000BB2", "S00000ZZ9"] and due == 2
    linked = f13.record_matches(storage.duck, todo, [
        CusipMatch(cusip="S00000BB2", symbol="BRK-B", figi="BBG000SYNBRK", security_type="common"),
    ], "openfigi", LATER)  # fmt: skip
    assert linked == 1 and f13.securities(storage.duck, "iss_b") == ["sec_b"]
    assert f13.pending(storage.duck, LATER, 10) == ([], 0)
    assert f13.pending(storage.duck, LATER + f13.REMAP_AFTER + timedelta(days=1), 10)[0] == [
        "S00000ZZ9"
    ]


filing_st = st.builds(
    lambda cik, day, kind, shares: (cik, day, kind, shares),
    st.sampled_from(["1", "2", "3"]),
    st.integers(0, 60),
    st.sampled_from([None, "restatement", "new_holdings"]),
    st.integers(1, 1000),
)


@settings(max_examples=40, deadline=None)
@given(st.lists(filing_st, min_size=1, max_size=8), st.integers(0, 70))
def test_positions_are_point_in_time(tmp_path_factory: Any, rows: list[Any], day: int) -> None:
    """Filings after the cutoff never change positions at the cutoff (rule 5)."""
    opened = open_storage(DataDir(tmp_path_factory.mktemp("pit") / "data"))
    try:
        with opened.duck.cursor() as cur:
            cur.execute("INSERT INTO security (id, issuer_id, figi, ticker, active) "
                        "VALUES ('sec_a', 'iss_a', 'BBG000SYNAAP', 'AAPL', true)")  # fmt: skip
        start = date(2026, 7, 1)
        cutoff = datetime.combine(start + timedelta(days=day), datetime.min.time(), UTC)
        filings = [filing(f"A{i}", cik, Q2, start + timedelta(days=d), kind)
                   for i, (cik, d, kind, _) in enumerate(rows)]  # fmt: skip
        holdings = [
            Form13FHolding(accession=f"A{i}", cusip="S00000AA1", figi="BBG000SYNAAP",
                           issuer_name="X", shares=s, value_usd=s)
            for i, (*_, s) in enumerate(rows)
        ]  # fmt: skip
        load(opened, JUN_AUG, filings, holdings)
        everything = f13.positions(opened.duck, ["sec_a"], Q2, cutoff)
        known = [i for i, f in enumerate(filings) if f.filed_at <= cutoff]
        load(opened, JUN_AUG, [filings[i] for i in known], [holdings[i] for i in known])
        assert f13.positions(opened.duck, ["sec_a"], Q2, cutoff) == everything
    finally:
        opened.close()


# --- the job ------------------------------------------------------------------------------


class Handle:
    def __init__(self) -> None:
        self.info = SimpleNamespace(unit=None)
        self.skipped = self.failed = ""
        self.messages: list[str] = []

    async def skip(self, message: str) -> None:
        self.skipped = message

    async def fail(self, message: str) -> None:
        self.failed = message

    async def progress(
        self, done: int, total: int | None = None, message: str | None = None
    ) -> None:
        if message:
            self.messages.append(message)


class FakeRouter:
    def __init__(self, batches: list[Form13FBatch], cusip_error: Exception | None = None) -> None:
        self.batches = batches
        self.cusip_error = cusip_error
        self.cusip_calls: list[list[str]] = []

    async def call(self, capability: Capability, request: Any, **kw: Any) -> Any:
        if capability is Capability.OWNERSHIP_13F_DATASETS:
            return SimpleNamespace(data=[JUN_AUG], provider="sec_edgar")
        assert capability is Capability.REFERENCE_CUSIP
        self.cusip_calls.append(list(request.cusips))
        if self.cusip_error:
            raise self.cusip_error
        known = {"S00000BB2": CusipMatch(cusip="S00000BB2", symbol="BRK-B",
                                         figi="BBG000SYNBRK", security_type="common")}  # fmt: skip
        return SimpleNamespace(data=[known[c] for c in request.cusips if c in known],
                               provider="openfigi")  # fmt: skip

    async def stream(self, capability: Capability, request: Any, **kw: Any) -> Any:
        assert request.dataset_id == JUN_AUG.id

        async def gen() -> Any:
            for b in self.batches:
                yield b

        return SimpleNamespace(id="sec_edgar"), gen()

    def budget_wait(self, error: Any) -> None:
        return None


def run_job(
    storage: Storage, router: FakeRouter, capabilities: set[Capability]
) -> tuple[str, Handle]:
    registry = SimpleNamespace(supporting=lambda c: [object()] if c in capabilities else [])
    layer = SimpleNamespace(router=router, registry=registry,
                            last_failure={})  # fmt: skip
    router.last_failure = {}  # type: ignore[attr-defined]
    job = builtin.sync_13f(layer, storage)  # type: ignore[arg-type]
    handle = Handle()
    return asyncio.run(job.run(handle)), handle  # type: ignore[arg-type]


ALL = {Capability.OWNERSHIP_13F_DATASETS, Capability.REFERENCE_CUSIP}
BATCHES = [
    Form13FBatch(filings=[filing("1", "10", Q2, date(2026, 8, 1))]),
    Form13FBatch(holdings=[holding("1", 5, "S00000BB2"), holding("1", 7, "S00000ZZ9")]),
]


def test_job_loads_new_data_sets_and_maps_cusips(storage: Storage) -> None:
    router = FakeRouter(BATCHES)
    message, _ = run_job(storage, router, ALL)
    assert message == (
        "Jun-Aug 2026: 2 positions · 1 of 2 CUSIPs matched to US tickers (1 in your universe)"
    )
    assert sorted(router.cusip_calls[0]) == ["S00000BB2", "S00000ZZ9"]
    assert f13.securities(storage.duck, "iss_b") == ["sec_b"]
    again, _ = run_job(storage, FakeRouter([]), ALL)
    assert again == "13F data sets up to date"  # loaded already; nothing left to map


def test_job_skips_without_sec_and_explains_missing_openfigi(storage: Storage) -> None:
    message, handle = run_job(storage, FakeRouter(BATCHES), set())
    assert message == "" and "SEC EDGAR" in handle.skipped
    message, _ = run_job(storage, FakeRouter(BATCHES), {Capability.OWNERSHIP_13F_DATASETS})
    assert message.endswith(
        "CUSIPs not mapped: no provider offers CUSIP lookups (OpenFIGI is free)"
    )


def test_job_stops_mapping_when_lookups_fail(storage: Storage) -> None:
    error = AllProvidersFailedError(
        Capability.REFERENCE_CUSIP, [Attempt("openfigi", Outcome.ERROR)]
    )
    message, _ = run_job(storage, FakeRouter(BATCHES, cusip_error=error), ALL)
    assert message == (
        "Jun-Aug 2026: 2 positions · 2 left for later runs · "
        "CUSIP matching stopped: No provider answered"
    )


# --- API ----------------------------------------------------------------------------------


def test_api_is_gated_until_a_data_set_is_loaded(client: TestClient) -> None:
    r = client.get("/api/v1/ownership/AAPL/institutions")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["missing_capabilities"] == ["ownership.institutions"]
    assert body["data"]["holders"] == [] and body["data"]["period"] is None
    assert client.get("/api/v1/ownership/NOPE/institutions").status_code == 404


def test_api_reports_top_holders_changes_and_trend(client: TestClient) -> None:
    storage: Storage = client.app.state.storage  # type: ignore[attr-defined]
    client.get("/api/v1/ownership/AAPL/institutions")  # demo: resolving stores the security
    with storage.duck.cursor() as cur:
        sec_id, issuer_id = cur.execute(
            "SELECT id, issuer_id FROM security WHERE ticker = 'AAPL'"
        ).fetchone()  # type: ignore[misc]
        cur.execute(
            "INSERT INTO shares_outstanding VALUES (?, ?, 1000, ?, 'sec_edgar'), "
            "(?, ?, 1000, ?, 'sec_edgar')",
            [issuer_id, date(2026, 7, 20), datetime(2026, 7, 31, tzinfo=UTC),
             issuer_id, date(2026, 4, 20), datetime(2026, 4, 30, tzinfo=UTC)],
        )  # fmt: skip
    # "30" held other stocks in Q1 (so AAPL is new); "20" other stocks in Q2 (so it sold);
    # "40" filed an empty Q1 report (so its change is unknown).
    load(storage, MAR_MAY, [filing("q1a", "10", Q1, date(2026, 5, 1)),
                            filing("q1b", "20", Q1, date(2026, 5, 2)),
                            filing("q1c", "30", Q1, date(2026, 5, 2)),
                            filing("q1d", "40", Q1, date(2026, 5, 2))],
         [holding("q1a", 100), holding("q1b", 50),
          holding("q1c", 7, cusip="S00000BB2")])  # fmt: skip
    load(storage, JUN_AUG, [filing("q2a", "10", Q2, date(2026, 8, 1)),
                            filing("q2b", "20", Q2, date(2026, 8, 3)),
                            filing("q2c", "30", Q2, date(2026, 8, 3)),
                            filing("q2d", "40", Q2, date(2026, 8, 3))],
         [holding("q2a", 160), holding("q2b", 7, cusip="S00000BB2"), holding("q2c", 40),
          holding("q2d", 20)], keep=[MAR_MAY.id, JUN_AUG.id])  # fmt: skip
    f13.record_matches(
        storage.duck,
        ["S00000AA1"],
        [CusipMatch(cusip="S00000AA1", symbol="AAPL", figi=None, security_type="common")],
        "openfigi",
        LATER,
    )
    assert f13.securities(storage.duck, issuer_id) == [sec_id]

    body = client.get("/api/v1/ownership/AAPL/institutions").json()
    data = body["data"]
    assert body["meta"]["missing_capabilities"] == []
    assert (data["period"], data["previous_period"]) == ("2026-06-30", "2026-03-31")
    assert [(h["filer_cik"], h["status"], h["change"]) for h in data["holders"]] == [
        ("10", "added", 60.0),
        ("30", "new", 40.0),
        ("40", "unreported", 0.0),
    ]
    assert (data["holder_count"], data["new_count"], data["sold_out_count"]) == (3, 1, 1)
    assert data["trend"] == [
        {"period": "2026-03-31", "holders": 2, "shares": 150.0, "ownership": 0.15},
        {"period": "2026-06-30", "holders": 3, "shares": 220.0, "ownership": 0.22},
    ]
    assert data["matched"] is True and len(data["datasets"]) == 2

    past = client.get("/api/v1/ownership/AAPL/institutions?as_of=2026-07-01").json()["data"]
    assert past["period"] == "2026-03-31" and past["previous_period"] is None


# --- opt-in scheduling ----------------------------------------------------------------------


def test_running_an_opt_in_job_once_does_not_schedule_it(client: TestClient) -> None:
    scheduler = client.app.state.scheduler  # type: ignore[attr-defined]
    from cerno.jobs.tracker import JobInfo, JobState

    info = JobInfo(id="r1", kind="sync_13f", label="13F", dataset="institutions",
                   state=JobState.RUNNING, created_at=datetime.now(UTC))  # fmt: skip
    scheduler.log(info)
    assert scheduler.get("sync_13f").enabled is False
    assert scheduler.update("sync_13f", enabled=True).enabled is True
    assert scheduler.get("sync_13f").next_run_at is not None


def test_zip_member_names_are_matched_case_insensitively(tmp_path: Path) -> None:
    path = tmp_path / "lower.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("2026q2/submission.tsv", FIX.tsv(FIX.SUBMISSION))
        zf.writestr("2026q2/coverpage.tsv", FIX.tsv(FIX.COVERPAGE))
        zf.writestr("2026q2/infotable.tsv", FIX.tsv(FIX.INFOTABLE))
    assert sum(len(b.holdings) for b in form13f.batches(path)) == 4
