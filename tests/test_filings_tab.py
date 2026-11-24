# SPDX-License-Identifier: AGPL-3.0-or-later
"""Filings tab (P1-07c; EQ-80, EQ-81, EQ-82): form groups, section splitting, the
risk-factor diff, point-in-time filtering and the API on demo data."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from cerno.app import routes_filings
from cerno.filings import forms
from cerno.filings.diff import risk_diff, sentences
from cerno.filings.sections import risk_factors, split
from cerno.plugin_sdk.schemas import Filing, FilingDocument

RISKS_2025 = """Our business depends on consumer demand. Demand fell in fiscal 2025.
Supply Chain Risks
We rely on a small number of suppliers in Asia. Tariffs may raise our costs.
Export controls could restrict our sales."""

RISKS_2026 = """Our business depends on consumer demand. Demand fell in fiscal 2026.
Supply Chain Risks
We rely on a small number of suppliers in Asia. Tariffs may raise our costs.
Artificial intelligence regulation could limit new products."""


def ten_k(risks: str) -> str:
    return f"""Apple Inc.
FORM 10-K
Table of Contents
Item 1. Business 3
Item 1A. Risk Factors 5
Item 7. Management's Discussion and Analysis 20
PART I
Item 1. Business
The Company designs, manufactures and markets smartphones and computers.
Item 1A.
Risk Factors
{risks}
PART II
Item 7. Management's Discussion and Analysis of Financial Condition
Revenue grew in every segment, led by services and wearables this year.
"""


def test_form_groups() -> None:
    cases = {
        "10-K": "annual", "10-K/A": "annual", "20-F": "annual", "10-Q": "quarterly",
        "8-K": "current", "8-K/A": "current", "DEF 14A": "proxy", "4": "insider",
        "4/A": "insider", "SC 13G/A": "ownership", "SCHEDULE 13D": "ownership",
        "S-1": "registration", "424B2": "registration", "CORRESP": "other",
    }  # fmt: skip
    assert {f: forms.group(f).value for f in cases} == cases


def test_ten_k_sections_skip_the_table_of_contents() -> None:
    sections = split(ten_k(RISKS_2026), "10-K")
    assert [s.id for s in sections] == ["cover", "1", "1A", "7"]
    assert "Table of Contents" in sections[0].text
    risks = risk_factors(sections, "10-K")
    assert risks is not None and risks.label == "Item 1A · Risk Factors"
    assert "Artificial intelligence regulation" in risks.text
    assert "PART II" not in sections[2].text.split("\n")[0]
    assert sections[3].label == "Item 7 · Management's Discussion and Analysis"


def test_ten_q_items_are_keyed_by_part() -> None:
    text = """PART I. FINANCIAL INFORMATION
Item 1. Financial Statements
Balance sheets and income statements for the quarter follow here.
Item 2. Management's Discussion and Analysis
Sales rose on strong demand for our newest products this quarter.
PART II. OTHER INFORMATION
Item 1. Legal Proceedings
Nothing material is pending against the Company this quarter.
Item 1A. Risk Factors
There have been no material changes to our risk factors."""
    sections = split(text, "10-Q")
    assert [s.id for s in sections] == ["cover", "I-1", "I-2", "II-1", "II-1A"]
    risks = risk_factors(sections, "10-Q")
    assert risks is not None and risks.id == "II-1A"


def test_eight_k_items_and_plain_documents() -> None:
    text = """Item 2.02 Results of Operations and Financial Condition
The Company announced results for its fiscal quarter today.
Item 9.01 Financial Statements and Exhibits
Exhibit 99.1 Press release."""
    sections = split(text, "8-K")
    assert [(s.id, s.label) for s in sections] == [
        ("2.02", "Item 2.02 · Results of Operations and Financial Condition"),
        ("9.01", "Item 9.01 · Financial Statements and Exhibits"),
    ]
    assert risk_factors(sections, "8-K") is None
    long_line = "Item 7 of our annual report " + "discusses results at length " * 8
    plain = split(f"Statement of changes in beneficial ownership.\n{long_line}", "4")
    assert [s.id for s in plain] == ["document"]


def test_sentence_split_keeps_quotes_and_numbers() -> None:
    assert sentences('He said "we grew." Margins were 45.2%. Costs rose!') == [
        'He said "we grew."',
        "Margins were 45.2%.",
        "Costs rose!",
    ]


def test_risk_diff_marks_added_edited_and_removed() -> None:
    diff = risk_diff(RISKS_2026, RISKS_2025)
    marked = [(s.text, s.status) for p in diff.paragraphs for s in p]
    assert ("Demand fell in fiscal 2026.", "edited") in marked
    assert ("Artificial intelligence regulation could limit new products.", "added") in marked
    assert ("Tariffs may raise our costs.", "same") in marked
    assert ("Supply Chain Risks", "same") in marked
    edited = next(s for p in diff.paragraphs for s in p if s.status == "edited")
    assert edited.prior == "Demand fell in fiscal 2025."
    assert diff.removed == ["Export controls could restrict our sales."]
    assert (diff.added, diff.edited, diff.unchanged) == (1, 1, 4)


def test_formatting_differences_are_not_changes() -> None:
    current = RISKS_2025 + ' Our "Brand" matters.'
    prior = RISKS_2025.replace(" ", "  ").replace("Asia", "ASIA") + " Our “brand” matters."
    diff = risk_diff(current, prior)
    assert diff.added == 0 and diff.edited == 0 and not diff.removed


def _filing(accession: str, form: str, filed: datetime) -> Filing:
    return Filing(
        accession=accession,
        form=form,
        filed_at=filed,
        url=f"https://www.sec.gov/Archives/edgar/data/1/{accession}.htm",
    )


FORMS = st.sampled_from(["10-K", "10-K/A", "10-Q", "8-K", "4"])
BASE = datetime(2020, 1, 1, tzinfo=UTC)
filings_st = st.lists(
    st.tuples(FORMS, st.integers(0, 2000)).map(
        lambda t: (t[0], BASE + timedelta(days=t[1], hours=t[1] % 24))
    ),
    max_size=40,
).map(lambda rows: [_filing(f"{i:010d}-20-{i:06d}", f, d) for i, (f, d) in enumerate(rows)])


@given(filings_st, st.integers(0, 2100))
def test_filings_are_point_in_time(filings: list[Filing], day: int) -> None:
    cutoff = BASE + timedelta(days=day)
    shown = forms.known(filings, cutoff)
    assert all(f.filed_at <= cutoff for f in shown)
    assert {f.accession for f in shown} == {f.accession for f in filings if f.filed_at <= cutoff}
    assert [f.filed_at for f in shown] == sorted((f.filed_at for f in shown), reverse=True)
    for current in shown:
        prior = forms.prior_annual(shown, current)
        if prior is not None:
            assert prior.form == "10-K" and prior.filed_at < current.filed_at
            assert not any(
                f.form == "10-K" and prior.filed_at < f.filed_at < current.filed_at for f in filings
            )


# --- API ----------------------------------------------------------------------------------


def test_filings_list_on_demo(client: TestClient) -> None:
    r = client.get("/api/v1/filings/aapl")
    assert r.status_code == 200, r.text
    body = r.json()
    data, meta = body["data"], body["meta"]
    assert data["symbol"] == "AAPL" and data["filings"]
    assert meta["provider"] == "demo"
    assert "filings.document" in meta["missing_capabilities"]
    groups = {f["group"] for f in data["filings"]}
    assert {"annual", "quarterly", "current", "proxy", "insider"} <= groups
    filed = [f["filed_at"] for f in data["filings"]]
    assert filed == sorted(filed, reverse=True)

    cutoff = date.fromisoformat(filed[len(filed) // 2][:10]) - timedelta(days=1)
    earlier = client.get(f"/api/v1/filings/AAPL?as_of={cutoff}").json()["data"]["filings"]
    assert earlier and len(earlier) < len(filed)
    assert all(f["filed_at"][:10] <= str(cutoff + timedelta(days=1)) for f in earlier)

    assert client.get("/api/v1/filings/NOPE").status_code == 404


def test_document_is_gated_without_a_document_provider(client: TestClient) -> None:
    ten_ks = [
        f for f in client.get("/api/v1/filings/AAPL").json()["data"]["filings"]
        if f["form"] == "10-K"
    ]  # fmt: skip
    r = client.get(f"/api/v1/filings/AAPL/{ten_ks[0]['accession']}")
    assert r.status_code == 200, r.text
    assert r.json()["data"] is None
    assert "filings.document" in r.json()["meta"]["missing_capabilities"]
    assert client.get("/api/v1/filings/AAPL/0000000000-00-000000").status_code == 404
    assert client.get(f"/api/v1/filings/AAPL/{ten_ks[0]['accession']}/risk-diff").status_code == 404


def test_reader_and_risk_diff_with_documents(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    listing = client.get("/api/v1/filings/AAPL").json()["data"]["filings"]
    ten_ks = [f for f in listing if f["form"] == "10-K"]
    latest, prior = ten_ks[0], ten_ks[1]
    texts = {latest["url"]: ten_k(RISKS_2026), prior["url"]: ten_k(RISKS_2025)}

    async def fake_document(_layer: object, filing: Filing) -> FilingDocument:
        return FilingDocument(url=filing.url, content_type="text/html", text=texts[filing.url])

    monkeypatch.setattr(routes_filings, "_document", fake_document)
    doc = client.get(f"/api/v1/filings/AAPL/{latest['accession']}").json()["data"]
    assert [s["id"] for s in doc["sections"]] == ["cover", "1", "1A", "7"]
    assert doc["risk_section"] == "1A"
    assert doc["diff_against"]["accession"] == prior["accession"]

    r = client.get(f"/api/v1/filings/AAPL/{latest['accession']}/risk-diff")
    assert r.status_code == 200, r.text
    diff = r.json()["data"]
    assert (diff["added"], diff["edited"], diff["removed_count"]) == (1, 1, 1)
    assert diff["prior"]["accession"] == prior["accession"]
    assert diff["removed"] == ["Export controls could restrict our sales."]

    ten_q = next(f for f in listing if f["form"] == "10-Q")
    texts[ten_q["url"]] = "Item 2. MD&A\nSales rose on strong demand for our products."
    q = client.get(f"/api/v1/filings/AAPL/{ten_q['accession']}").json()["data"]
    assert q["diff_against"] is None
    assert client.get(f"/api/v1/filings/AAPL/{ten_q['accession']}/risk-diff").status_code == 404
