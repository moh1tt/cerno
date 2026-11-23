# SPDX-License-Identifier: AGPL-3.0-or-later
"""The open taxonomy and the repo's universe lists (MD-13, MD-14)."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from cerno.core.bundled import bundled_data
from cerno.reference.lists import EtfCategory, core_etfs, sp500
from cerno.reference.taxonomy import (
    ClassifiedBy,
    Taxonomy,
    TaxonomyFile,
    load_taxonomy,
    taxonomy,
)

TAX = bundled_data("taxonomy")


def sec_codes() -> list[str]:
    with (TAX / "sec_sic_codes.csv").open(encoding="utf-8") as f:
        return [row["sic"] for row in csv.DictReader(f)]


def test_eleven_sectors_with_unique_ids() -> None:
    t = taxonomy()
    assert len(t.sectors) == 11
    assert 60 <= len(t.industries) <= 100
    assert all(i.sector_id in t.sector_by_id for i in t.industries.values())


def test_every_sec_code_maps_to_exactly_one_narrowest_industry() -> None:
    t = taxonomy()
    unmapped = []
    for code in sec_codes():
        spans = t.candidates(int(code))
        if len(spans) > 1:
            assert spans[0].width < spans[1].width, f"SIC {code}: two equally narrow entries"
        if t.industry_for_sic(code) is None:
            unmapped.append(code)
    assert unmapped == ["6189", "8880", "8888", "9721", "9995"]  # the unclassified_sic list


@pytest.mark.parametrize(
    ("sic", "industry"),
    [
        ("3571", "computer_hardware"),
        ("3674", "semiconductors"),
        ("2080", "beverages"),  # narrower than packaged foods' 2000-2099
        ("2070", "farm_products"),
        ("7372", "software"),
        ("7370", "it_services"),
        ("6798", "reits"),
        ("4922", "oil_gas_midstream"),
        ("4924", "gas_utilities"),
        ("0100", "farm_products"),
        ("100", "farm_products"),  # SEC sometimes drops the leading zero
    ],
)
def test_sic_examples(sic: str, industry: str) -> None:
    found = taxonomy().industry_for_sic(sic)
    assert found is not None and found.id == industry


def test_overrides_win_and_blanks_stay_unclassified() -> None:
    t = taxonomy()
    alphabet = t.classify(cik="1652044", sic="7370")
    assert alphabet is not None
    assert (alphabet.industry_id, alphabet.sector_id, alphabet.by) == (
        "interactive_media",
        "communications",
        ClassifiedBy.OVERRIDE,
    )
    # An override applies even before a SIC code is known.
    assert t.classify(cik="0001403161", sic=None) is not None
    plain = t.classify(cik="320193", sic="3571")
    assert plain is not None and plain.by is ClassifiedBy.SIC
    for sic in (None, "", "  ", "abc", "9995", "0001"):
        assert t.classify(cik="1", sic=sic) is None


@given(st.integers(min_value=0, max_value=9999))
def test_lookup_returns_the_narrowest_containing_industry(code: int) -> None:
    t = taxonomy()
    found = t.industry_for_sic(code)
    spans = t.candidates(code)
    if found is None:
        assert not spans or str(code).zfill(4) in {"6189", "8880", "8888", "9721", "9995"}
    else:
        assert spans and found.id == spans[0].industry_id


def test_override_file_is_well_formed() -> None:
    t = taxonomy()
    with (TAX / "overrides.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows and len(rows) == len(t.overrides)
    for row in rows:
        assert len(row["cik"]) == 10 and row["cik"].isdigit(), row
        assert row["industry"] in t.industries, row
        assert row["company"].strip() and row["reason"].strip(), row


def _spec(**changes: object) -> dict[str, object]:
    spec: dict[str, object] = {
        "version": 1,
        "sectors": [
            {"id": "a", "name": "A", "industries": [{"id": "x", "name": "X", "sic": ["1000"]}]}
        ],
    }
    spec.update(changes)
    return spec


def test_bad_taxonomy_files_are_rejected() -> None:
    backwards = {"id": "x", "name": "X", "sic": ["2000-1000"]}
    with pytest.raises(ValidationError):
        TaxonomyFile.model_validate(
            _spec(sectors=[{"id": "a", "name": "A", "industries": [backwards]}])
        )
    with pytest.raises(ValidationError):
        TaxonomyFile.model_validate(_spec(extra_key=True))
    dup = _spec(
        sectors=[
            {"id": "a", "name": "A", "industries": [{"id": "x", "name": "X"}]},
            {"id": "b", "name": "B", "industries": [{"id": "x", "name": "X2"}]},
        ]
    )
    with pytest.raises(ValueError, match="duplicate industry"):
        Taxonomy(TaxonomyFile.model_validate(dup), {})
    with pytest.raises(ValueError, match="unknown industry"):
        Taxonomy(TaxonomyFile.model_validate(_spec()), {"0000000001": "nope"})


def test_duplicate_override_rows_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "taxonomy.yaml").write_text(
        "version: 1\nsectors:\n  - {id: a, name: A, industries: [{id: x, name: X}]}\n",
        encoding="utf-8",
    )
    (tmp_path / "overrides.csv").write_text(
        "cik,industry,company,reason\n1,x,Co,r\n0000000001,x,Co,r\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="overridden twice"):
        load_taxonomy(tmp_path)


def test_sp500_list() -> None:
    members = sp500()
    assert 490 <= len(members) <= 520
    tickers = [m.ticker for m in members]
    assert len(set(tickers)) == len(tickers)
    assert {"AAPL", "BRK-B", "GOOG", "GOOGL"} <= set(tickers)  # share classes use a dash
    assert all(len(m.cik) == 10 for m in members)
    assert all(m.added is None or m.added <= date.today() for m in members)
    assert (bundled_data("universe") / "sp500.source.json").is_file()


def test_core_etfs_track_real_taxonomy_ids() -> None:
    t = taxonomy()
    etfs = core_etfs()
    assert len({e.ticker for e in etfs}) == len(etfs)
    sector_funds = [e for e in etfs if e.category is EtfCategory.SECTOR]
    assert sorted(e.tracks or "" for e in sector_funds) == sorted(t.sector_by_id)
    for e in etfs:
        if e.category is EtfCategory.INDUSTRY:
            assert e.tracks in t.industries, e
        elif e.category is not EtfCategory.SECTOR:
            assert e.tracks is None, e
        assert e.ref().security_type == "etf"
