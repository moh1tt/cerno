# SPDX-License-Identifier: AGPL-3.0-or-later
"""The open sector/industry taxonomy and SIC → industry classification (MD-13).

Data lives in `data/taxonomy/` (community-editable, CC0); this module only loads,
validates and applies it. Rules: a CIK override wins; else the narrowest SIC range that
contains the code; codes in `unclassified_sic` and missing codes stay unclassified.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cerno.core.bundled import bundled_data

_ID = r"^[a-z][a-z0-9_]*$"
_RANGE = re.compile(r"^(\d{4})(?:-(\d{4}))?$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IndustryDef(_Strict):
    id: str = Field(pattern=_ID)
    name: str = Field(min_length=1)
    sic: list[str] = Field(default_factory=list)

    @field_validator("sic")
    @classmethod
    def _ranges(cls, value: list[str]) -> list[str]:
        for item in value:
            match = _RANGE.match(item)
            if not match or (match.group(2) and match.group(2) < match.group(1)):
                raise ValueError(f"bad SIC code or range: {item!r}")
        return value


class SectorDef(_Strict):
    id: str = Field(pattern=_ID)
    name: str = Field(min_length=1)
    industries: list[IndustryDef] = Field(min_length=1)


class TaxonomyFile(_Strict):
    version: int
    sectors: list[SectorDef] = Field(min_length=1)
    unclassified_sic: list[str] = Field(default_factory=list)


class ClassifiedBy(StrEnum):
    SIC = "sic"
    OVERRIDE = "override"


@dataclass(frozen=True, slots=True)
class Industry:
    id: str
    name: str
    sector_id: str


@dataclass(frozen=True, slots=True)
class Sector:
    id: str
    name: str
    industries: tuple[Industry, ...]


@dataclass(frozen=True, slots=True)
class Classification:
    sector_id: str
    industry_id: str
    by: ClassifiedBy


@dataclass(frozen=True, slots=True)
class _Span:
    lo: int
    hi: int
    industry_id: str

    @property
    def width(self) -> int:
        return self.hi - self.lo


class Taxonomy:
    def __init__(self, spec: TaxonomyFile, overrides: dict[str, str]) -> None:
        self.version = spec.version
        self.sectors: tuple[Sector, ...] = tuple(
            Sector(s.id, s.name, tuple(Industry(i.id, i.name, s.id) for i in s.industries))
            for s in spec.sectors
        )
        self.industries: dict[str, Industry] = {}
        for sector in self.sectors:
            for industry in sector.industries:
                if industry.id in self.industries:
                    raise ValueError(f"duplicate industry id {industry.id!r}")
                self.industries[industry.id] = industry
        sector_ids = [s.id for s in self.sectors]
        if len(set(sector_ids)) != len(sector_ids):
            raise ValueError("duplicate sector id")
        self.sector_by_id = {s.id: s for s in self.sectors}

        self._spans: list[_Span] = []
        for sector_def in spec.sectors:
            for ind in sector_def.industries:
                for item in ind.sic:
                    match = _RANGE.match(item)
                    assert match  # validated above
                    lo = int(match.group(1))
                    self._spans.append(_Span(lo, int(match.group(2) or lo), ind.id))
        self._unclassified = {int(c) for c in spec.unclassified_sic}

        for cik, industry_id in overrides.items():
            if industry_id not in self.industries:
                raise ValueError(f"override for CIK {cik} names unknown industry {industry_id!r}")
        self.overrides = overrides

    def candidates(self, sic: int) -> list[_Span]:
        """Every span containing `sic`, narrowest first."""
        return sorted((s for s in self._spans if s.lo <= sic <= s.hi), key=lambda s: s.width)

    def industry_for_sic(self, sic: str | int | None) -> Industry | None:
        if sic is None or str(sic).strip() == "":
            return None
        try:
            code = int(sic)
        except ValueError:
            return None
        if code in self._unclassified:
            return None
        spans = self.candidates(code)
        return self.industries[spans[0].industry_id] if spans else None

    def classify(self, *, cik: str | None, sic: str | int | None) -> Classification | None:
        if cik:
            override = self.overrides.get(f"{int(cik):010d}")
            if override:
                return Classification(
                    self.industries[override].sector_id, override, ClassifiedBy.OVERRIDE
                )
        industry = self.industry_for_sic(sic)
        if industry is None:
            return None
        return Classification(industry.sector_id, industry.id, ClassifiedBy.SIC)


def read_overrides(path: Path) -> dict[str, str]:
    """`overrides.csv` → {10-digit CIK: industry id}; duplicate CIKs are an error."""
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cik = f"{int(row['cik']):010d}"
            if cik in out:
                raise ValueError(f"CIK {cik} is overridden twice in {path.name}")
            out[cik] = row["industry"].strip()
    return out


def load_taxonomy(root: Path | None = None) -> Taxonomy:
    root = root or bundled_data("taxonomy")
    spec = TaxonomyFile.model_validate(
        yaml.safe_load((root / "taxonomy.yaml").read_text(encoding="utf-8"))
    )
    return Taxonomy(spec, read_overrides(root / "overrides.csv"))


@cache
def taxonomy() -> Taxonomy:
    """The bundled taxonomy, loaded once."""
    return load_taxonomy()
