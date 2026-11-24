# SPDX-License-Identifier: AGPL-3.0-or-later
"""Valuation (methodology §8; EQ-30, EQ-32, EQ-33): formulas against hand-computed values,
the shared DCF fixtures for the browser mirror, point-in-time history and the API."""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cerno.fundamentals.store import Basis
from cerno.quant import stats as q
from cerno.quant import valuation as v
from cerno.securities.valuation import Fundamentals, _source
from cerno.storage import Storage
from tests.test_fundamentals import ISSUER, fact, filed, storage, store

__all__ = ["storage"]

CASES = Path(__file__).parents[1] / "web" / "src" / "ticker" / "dcf-cases.json"


def inputs(**kw: float) -> v.DcfInputs:
    base = {
        "revenue": 100.0,
        "growth": 0.03,
        "margin": 0.2,
        "wacc": 0.08,
        "terminal_growth": 0.03,
        "debt": 0.0,
        "cash": 0.0,
        "shares": 1.0,
    }
    return v.DcfInputs(**(base | kw))


def test_dcf_with_constant_growth_is_a_growing_perpetuity() -> None:
    # FCFF_1 = 100 * 1.03 * 0.2 = 20.6; EV = 20.6 / (0.08 - 0.03) = 412.
    r = v.dcf(inputs())
    assert r is not None
    assert r.enterprise_value == pytest.approx(412.0)
    assert r.fcff[0] == pytest.approx(20.6)
    # Equity = EV - debt + cash, per share.
    r = v.dcf(inputs(debt=50.0, cash=18.0, shares=4.0))
    assert r is not None and r.per_share == pytest.approx((412 - 50 + 18) / 4)


def test_dcf_fades_growth_to_terminal_and_rejects_bad_spreads() -> None:
    assert v.growth_path(0.2, 0.02) == pytest.approx([0.2] * 5 + [0.164, 0.128, 0.092, 0.056, 0.02])
    r = v.dcf(inputs(growth=0.2, terminal_growth=0.02))
    assert r is not None and len(r.fcff) == 10
    assert r.fcff[5] == pytest.approx(r.fcff[4] * 1.164)
    assert 0 < r.terminal_share < 1
    assert v.dcf(inputs(wacc=0.034, terminal_growth=0.03)) is None  # spread < 0.5pp
    assert v.dcf(inputs(shares=0.0)) is None


def test_reverse_dcf_recovers_the_growth() -> None:
    # Constant growth equal to terminal: value = FCF0 (1 + g) / (r - g) = 10 * 1.03 / 0.05.
    assert v.reverse_dcf(206.0, 10.0, 0.08, 0.03) == pytest.approx(0.03, abs=1e-6)
    ev = v._constant_growth_value(10.0, 0.12, 0.09, 0.025)
    assert v.reverse_dcf(ev, 10.0, 0.09, 0.025) == pytest.approx(0.12, abs=1e-6)
    assert v.reverse_dcf(206.0, -1.0, 0.08, 0.03) is None
    assert v.reverse_dcf(1e30, 10.0, 0.08, 0.03) is None  # beyond +100% a year


def test_wacc_tax_and_cost_of_debt() -> None:
    # 0.8 * (0.04 + 1.2 * 0.05) + 0.2 * 0.05 * (1 - 0.25) = 0.08 + 0.0075.
    assert v.wacc(80.0, 20.0, 1.2, 0.04, 0.05, 0.25) == pytest.approx(0.0875)
    assert v.wacc(0.0, 0.0, 1.0, 0.04, 0.05, 0.25) == pytest.approx(0.09)
    assert v.tax_rate(25.0, 100.0) == pytest.approx(0.25)
    assert v.tax_rate(60.0, 100.0) == pytest.approx(0.35)  # clamped
    assert v.tax_rate(5.0, -10.0) == v.DEFAULT_TAX
    assert v.cost_of_debt(4.0, 100.0, 0.04) == pytest.approx(0.04)
    assert v.cost_of_debt(None, 100.0, 0.04) == pytest.approx(0.055)
    assert v.fcff(120.0, 20.0, 10.0, 0.25) == pytest.approx(107.5)


def test_multiples_bands_and_percentiles() -> None:
    assert v.ratio(100.0, 4.0) == 25.0
    assert v.ratio(100.0, -4.0) is None and v.ratio(100.0, 0.0) is None
    assert v.enterprise_value(100.0, 30.0, 10.0) == 120.0
    assert v.cagr(100.0, 161.051, 5) == pytest.approx(0.1)

    start = date(2015, 1, 2)
    days = [start + timedelta(weeks=i) for i in range(400)]
    values: list[float | None] = [1.0 if i % 2 else 3.0 for i in range(400)]
    out = v.bands(days, values)
    assert out[50].mean is None  # under two years of history
    b = out[200]
    assert b.mean == pytest.approx(2.0, abs=0.02)
    assert b.upper == pytest.approx(3.0, abs=0.02) and b.lower == pytest.approx(1.0, abs=0.02)
    # The window is five years: older values drop out.
    values = [10.0] * 100 + [2.0] * 300
    assert v.bands(days, values)[-1].mean == pytest.approx(2.0)
    assert v.percentile(2.0, [1.0, 2.0, 3.0, None]) == pytest.approx(2 / 3)
    assert v.percentile(None, [1.0]) is None


def _cases() -> list[dict[str, object]]:
    grid = [
        {
            "revenue": 1000.0,
            "growth": 0.12,
            "margin": 0.18,
            "wacc": 0.09,
            "terminal_growth": 0.025,
            "debt": 150.0,
            "cash": 300.0,
            "shares": 50.0,
        },
        {
            "revenue": 391e9,
            "growth": 0.06,
            "margin": 0.27,
            "wacc": 0.0875,
            "terminal_growth": 0.025,
            "debt": 97e9,
            "cash": 65e9,
            "shares": 14.9e9,
        },
        {
            "revenue": 50.0,
            "growth": -0.05,
            "margin": 0.05,
            "wacc": 0.11,
            "terminal_growth": 0.01,
            "debt": 80.0,
            "cash": 5.0,
            "shares": 3.0,
        },
        {
            "revenue": 10.0,
            "growth": 0.4,
            "margin": -0.1,
            "wacc": 0.12,
            "terminal_growth": 0.03,
            "debt": 0.0,
            "cash": 2.0,
            "shares": 1.0,
        },
        {
            "revenue": 100.0,
            "growth": 0.05,
            "margin": 0.2,
            "wacc": 0.03,
            "terminal_growth": 0.028,
            "debt": 0.0,
            "cash": 0.0,
            "shares": 1.0,
        },
    ]
    out: list[dict[str, object]] = []
    for g in grid:
        x = v.DcfInputs(**g)
        r = v.dcf(x)
        waccs = [x.wacc + d for d in (-0.01, -0.005, 0.0, 0.005, 0.01)]
        growths = [x.terminal_growth + d for d in (-0.005, -0.0025, 0.0, 0.0025, 0.005)]
        fcff0 = x.revenue * x.margin
        ev = r.enterprise_value if r else None
        out.append({
            "inputs": g,
            "per_share": r.per_share if r else None,
            "enterprise_value": ev,
            "terminal_share": r.terminal_share if r else None,
            "fcff": list(r.fcff) if r else None,
            "sensitivity": {"waccs": waccs, "growths": growths,
                            "values": v.sensitivity(x, waccs, growths)},
            "reverse": {"ev": ev, "fcff0": fcff0,
                        "growth": v.reverse_dcf(ev, fcff0, x.wacc, x.terminal_growth)
                        if ev else None},
        })  # fmt: skip
    return out


def test_browser_mirror_fixtures_are_current() -> None:
    """`web/src/ticker/dcf.test.ts` checks the TypeScript DCF against these values.
    Set CERNO_WRITE_FIXTURES=1 to regenerate after changing the model."""
    cases = _cases()
    if os.environ.get("CERNO_WRITE_FIXTURES") == "1" or not CASES.exists():
        CASES.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    assert json.loads(CASES.read_text(encoding="utf-8")) == json.loads(json.dumps(cases))


QUARTER_ENDS = [
    date(2022, 3, 31),
    date(2022, 6, 30),
    date(2022, 9, 30),
    date(2022, 12, 31),
    date(2023, 3, 31),
    date(2023, 6, 30),
    date(2023, 9, 30),
    date(2023, 12, 31),
]


@settings(
    max_examples=30, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    filings=st.lists(
        st.tuples(st.integers(0, 7), st.integers(20, 400), st.integers(1, 500)),
        min_size=1,
        max_size=12,
    ),
    as_of_days=st.integers(0, 1200),
)
def test_history_uses_only_first_reports_public_by_the_day(
    storage: Storage, filings: list[tuple[int, int, int]], as_of_days: int
) -> None:
    facts = [
        fact("us-gaap:Revenues", value, QUARTER_ENDS[i].isoformat(),
             (QUARTER_ENDS[i] - timedelta(days=89)).replace(day=1).isoformat(),
             on=(QUARTER_ENDS[i] + timedelta(days=lag)).isoformat(), accn=f"A{n}", form="10-Q")
        for n, (i, lag, value) in enumerate(filings)
    ]  # fmt: skip
    store(storage, facts)
    now = datetime(2027, 1, 1, tzinfo=UTC)
    source = _source(storage.duck, ISSUER, now, Basis.ORIGINAL, 40)
    cutoff = filed((date(2022, 4, 1) + timedelta(days=as_of_days)).isoformat())
    first: dict[date, tuple[datetime, float]] = {}
    for f in sorted(facts, key=lambda f: (f.filed_at, f.accession or "")):
        first.setdefault(f.period_end, (f.filed_at, f.value))
    known = [q.Quarter(None, end, val) for end, (at, val) in first.items() if at <= cutoff]
    got = source.known(cutoff).get("revenue")
    expected = q.trailing(
        [q.Quarter(e - timedelta(days=90), e, x.value) for x in known for e in [x.end]], []
    )
    assert got == pytest.approx(expected) if expected is not None else got is None


def test_fundamentals_derived_values() -> None:
    f = Fundamentals({
        "net_income": 50.0, "operating_income": 70.0, "depreciation_amortization": 10.0,
        "cfo": 90.0, "capex": 30.0, "short_term_debt": 5.0, "long_term_debt": None,
        "cash": 20.0,
    })  # fmt: skip
    assert (f.net_income, f.ebitda, f.fcf, f.debt, f.cash) == (50.0, 80.0, 60.0, 5.0, 20.0)
    assert Fundamentals({}).debt is None


def test_valuation_api_on_demo(client: TestClient) -> None:
    r = client.get("/api/v1/valuation/AAPL")
    assert r.status_code == 200, r.text
    body = r.json()
    data, meta = body["data"], body["meta"]
    assert "macro.series" in meta["missing_capabilities"]
    assert {m["id"] for m in data["multiples"]} == {"pe_hist", "ev_ebitda", "ev_sales", "p_fcf"}
    pe = next(m for m in data["multiples"] if m["id"] == "pe_hist")
    assert pe["points"] and pe["current"] is not None and 0 <= pe["percentile_5y"] <= 1
    assert any(p["mean"] is not None for p in pe["points"])
    dcf = data["dcf"]
    assert dcf["risk_free_source"] == "default" and dcf["risk_free"] == v.DEFAULT_RISK_FREE
    assert dcf["revenue"] > 0 and dcf["shares"] > 0
    assert dcf["wacc"] > dcf["terminal_growth"]
    assert dcf["implied_growth"] is None or -0.5 < dcf["implied_growth"] < 1
    assert dcf["beta"] != 1.0  # the benchmark's prices were stored for it
    years = client.get("/api/v1/fundamentals/AAPL", params={"period": "annual", "limit": 6}).json()[
        "data"
    ]
    revenue = next(r for r in years["rows"] if r["item"] == "revenue")["values"]
    assert dcf["growth_5y"] == pytest.approx(
        (revenue[0]["value"] / revenue[5]["value"]) ** (1 / 5) - 1, abs=2e-3
    )

    earlier = client.get("/api/v1/valuation/AAPL", params={"as_of": "2024-06-28"}).json()["data"]
    assert earlier["as_of"] <= "2024-06-28"
    for m in earlier["multiples"]:
        assert all(p["date"] <= "2024-06-28" for p in m["points"])
    assert client.get("/api/v1/valuation/ZZZZZZ").status_code == 404
