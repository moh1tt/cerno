# SPDX-License-Identifier: AGPL-3.0-or-later
"""Financials tab (EQ-20..24): TTM columns, as-first-reported basis, YoY and common-size,
and CSV/XLSX export."""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cerno.fundamentals.concept_map import Statement, concept_map
from cerno.fundamentals.export import to_csv, to_xlsx
from cerno.fundamentals.store import Basis, View, statement_table
from cerno.quant import statements as qs
from cerno.storage import Storage
from tests.test_fundamentals import FY23, ISSUER, NOW, fact, filed, storage, store

__all__ = ["storage"]  # the fixture, re-used

QUARTERS = [
    ("2023-03-31", "2023-01-01", 20.0),
    ("2023-06-30", "2023-04-01", 25.0),
    ("2023-09-30", "2023-07-01", 30.0),
    ("2023-12-31", "2023-10-01", 35.0),
    ("2024-03-31", "2024-01-01", 40.0),
]


def test_yoy_and_common_size() -> None:
    ends = [date(2024, 12, 31), date(2023, 12, 31), date(2022, 12, 31)]
    assert qs.yoy(ends, [120.0, 100.0, None]) == [pytest.approx(0.2), None, None]
    # A negative base: the change is measured on its absolute value.
    assert qs.yoy(ends, [-5.0, -10.0, 0.0]) == [pytest.approx(0.5), None, None]
    quarters = [date(2024, 3, 31), date(2023, 12, 31), date(2023, 4, 1), date(2023, 3, 31)]
    # 2023-03-31 and 2023-04-01 both end a year before: ambiguous, so none.
    assert qs.year_ago(quarters) == [None, None, None, None]
    assert qs.year_ago(quarters[:2] + quarters[3:]) == [2, None, None]
    assert qs.common_size([50.0, None, 3.0], [200.0, 100.0, 0.0]) == [0.25, None, None]


def test_ttm_columns_sum_four_contiguous_quarters(storage: Storage) -> None:
    store(storage, [
        fact("us-gaap:Revenues", v, end, start, accn=f"Q{end}", form="10-Q", on="2024-05-01")
        for end, start, v in QUARTERS
    ])  # fmt: skip
    table = statement_table(
        storage.duck, ISSUER, concept_map(), Statement.INCOME, View.TTM, NOW, 10
    )
    assert [p.end for p in table.periods] == [date(2024, 3, 31), date(2023, 12, 31)]
    assert table.periods[0].start == date(2023, 4, 1)
    cells = table.rows["revenue"]
    assert [c.value if c else None for c in cells] == [130, 110]  # 25+30+35+40, 20+...+35
    assert cells[0] is not None and cells[0].derived


def test_ttm_skips_gaps_and_keeps_balance_sheets_as_quarters(storage: Storage) -> None:
    gap = [q for q in QUARTERS if q[0] != "2023-06-30"]
    store(storage, [
        fact("us-gaap:Revenues", v, end, start, accn=f"Q{end}", form="10-Q", on="2024-05-01")
        for end, start, v in gap
    ] + [
        fact("us-gaap:Assets", 500, "2024-03-31", accn="Q2024-03-31", form="10-Q",
             on="2024-05-01"),
    ])  # fmt: skip
    table = statement_table(storage.duck, ISSUER, concept_map(), Statement.INCOME, View.TTM, NOW)
    assert all(c is None for c in table.rows["revenue"])
    bs = statement_table(storage.duck, ISSUER, concept_map(), Statement.BALANCE, View.TTM, NOW)
    assert bs.rows["total_assets"][0] is not None


def test_original_basis_shows_values_as_first_reported(storage: Storage) -> None:
    store(storage, [
        fact("us-gaap:Revenues", 100, *FY23, on="2024-02-01", accn="K23"),
        fact("us-gaap:Revenues", 95, *FY23, on="2025-02-01", accn="K24"),
    ])  # fmt: skip
    cmap = concept_map()
    latest = statement_table(storage.duck, ISSUER, cmap, Statement.INCOME, View.ANNUAL, NOW)
    first = statement_table(
        storage.duck, ISSUER, cmap, Statement.INCOME, View.ANNUAL, NOW, basis=Basis.ORIGINAL
    )
    a, b = latest.rows["revenue"][0], first.rows["revenue"][0]
    assert a is not None and b is not None
    assert (a.value, a.restated, a.accession) == (95, True, "K24")
    assert (b.value, b.restated, b.accession) == (100, True, "K23")
    assert b.filed_at == filed("2024-02-01")


def test_csv_and_xlsx() -> None:
    rows = [["Item", "2024-12-31"], ["Revenue, net", 1.5e9], ["Note <&>", None]]
    assert to_csv(rows) == 'Item,2024-12-31\n"Revenue, net",1500000000.0\nNote <&>,\n'
    data = to_xlsx("AAPL income/annual", rows)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert "xl/workbook.xml" in z.namelist()
        sheet = z.read("xl/worksheets/sheet1.xml").decode()
        assert '<c r="B2"><v>1500000000.0</v></c>' in sheet
        assert "Note &lt;&amp;&gt;" in sheet and 'r="B3"' not in sheet
        assert 'name="AAPL income annual"' in z.read("xl/workbook.xml").decode()


def test_financials_api_on_demo(client: TestClient) -> None:
    r = client.get("/api/v1/fundamentals/AAPL", params={"period": "quarterly", "limit": 10})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert len(data["periods"]) == 10 and data["basis"] == "latest"
    revenue = next(row for row in data["rows"] if row["item"] == "revenue")
    assert len(revenue["yoy"]) == len(revenue["values"]) == 10
    assert revenue["yoy"][-1] is not None  # a year of extra quarters loaded for the oldest
    assert revenue["common_size"][0] == pytest.approx(1.0)
    gross = next((row for row in data["rows"] if row["item"] == "gross_profit"), None)
    if gross and gross["values"][0]:
        assert 0 < gross["common_size"][0] < 1

    ttm = client.get("/api/v1/fundamentals/AAPL", params={"period": "ttm"}).json()["data"]
    assert ttm["period"] == "ttm" and ttm["periods"]
    cash = client.get(
        "/api/v1/fundamentals/AAPL", params={"statement": "cash_flow", "period": "annual"}
    ).json()["data"]
    cfo = next(row for row in cash["rows"] if row["item"] == "cfo")
    assert cfo["common_size"][0] is not None  # cash flow as a share of revenue

    csv = client.get("/api/v1/fundamentals/AAPL/export", params={"format": "csv"})
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert "AAPL-income-annual.csv" in csv.headers["content-disposition"]
    assert csv.text.splitlines()[0].startswith("Item,Unit,")
    xlsx = client.get("/api/v1/fundamentals/AAPL/export", params={"format": "xlsx"})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"


@settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    filings=st.lists(
        st.tuples(st.integers(0, 7), st.integers(20, 400), st.integers(1, 500)),
        min_size=1,
        max_size=14,
    ),
    as_of_days=st.integers(0, 1200),
)
def test_ttm_and_original_basis_are_point_in_time(
    storage: Storage, filings: list[tuple[int, int, int]], as_of_days: int
) -> None:
    """Quarter q (2022 Q1 + q) filed `lag` days after its end: the TTM column at each end is
    the sum of the four quarters known by the cutoff, using first or latest reports."""
    quarter_ends = [
        date(2022, 3, 31),
        date(2022, 6, 30),
        date(2022, 9, 30),
        date(2022, 12, 31),
        date(2023, 3, 31),
        date(2023, 6, 30),
        date(2023, 9, 30),
        date(2023, 12, 31),
    ]
    starts = [date(2022, 1, 1), date(2022, 4, 1), date(2022, 7, 1), date(2022, 10, 1),
              date(2023, 1, 1), date(2023, 4, 1), date(2023, 7, 1), date(2023, 10, 1)]  # fmt: skip
    facts = [
        fact("us-gaap:Revenues", value, quarter_ends[q].isoformat(), starts[q].isoformat(),
             on=(quarter_ends[q] + timedelta(days=lag)).isoformat(), accn=f"A{n}", form="10-Q")
        for n, (q, lag, value) in enumerate(filings)
    ]  # fmt: skip
    store(storage, facts)
    cutoff = filed((date(2022, 4, 1) + timedelta(days=as_of_days)).isoformat())
    for basis in Basis:
        known: dict[date, float] = {}
        for f in sorted(facts, key=lambda f: (f.filed_at, f.accession or "")):
            if f.filed_at <= cutoff and (basis is Basis.LATEST or f.period_end not in known):
                known[f.period_end] = f.value
        table = statement_table(
            storage.duck, ISSUER, concept_map(), Statement.INCOME, View.TTM, cutoff, 10, basis
        )
        for period, cell in zip(table.periods, table.rows["revenue"], strict=True):
            i = quarter_ends.index(period.end)
            window = quarter_ends[i - 3 : i + 1] if i >= 3 else []
            if cell is None:
                assert not window or not all(e in known for e in window)
                continue
            assert cell.filed_at <= cutoff
            assert cell.value == pytest.approx(sum(known[e] for e in window))
