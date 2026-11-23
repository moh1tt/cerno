# SPDX-License-Identifier: AGPL-3.0-or-later
"""Universe lists kept in the repo (MD-14): S&P 500 membership and core ETFs.

Both are small CSVs under `data/universe/`, refreshed by script or by hand from public
sources (see that folder's README).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from functools import cache
from pathlib import Path

from cerno.core.bundled import bundled_data
from cerno.plugin_sdk.schemas import SecurityRef

SP500 = "sp500"
"""`index_member.index_id` for the S&P 500."""


class EtfCategory(StrEnum):
    BROAD_MARKET = "broad_market"
    SECTOR = "sector"
    INDUSTRY = "industry"
    BOND = "bond"
    COMMODITY = "commodity"
    INTERNATIONAL = "international"
    FACTOR = "factor"


@dataclass(frozen=True, slots=True)
class IndexMember:
    ticker: str
    cik: str
    name: str
    added: date | None


@dataclass(frozen=True, slots=True)
class Etf:
    ticker: str
    name: str
    category: EtfCategory
    tracks: str | None
    """Taxonomy sector or industry id the fund follows (sector and industry funds)."""

    def ref(self) -> SecurityRef:
        return SecurityRef(symbol=self.ticker, name=self.name, security_type="etf")


def read_index(path: Path) -> list[IndexMember]:
    with path.open(encoding="utf-8", newline="") as f:
        return [
            IndexMember(
                ticker=row["ticker"].strip().upper(),
                cik=f"{int(row['cik']):010d}",
                name=row["name"].strip(),
                added=date.fromisoformat(row["added"]) if row["added"].strip() else None,
            )
            for row in csv.DictReader(f)
        ]


def read_etfs(path: Path) -> list[Etf]:
    with path.open(encoding="utf-8", newline="") as f:
        return [
            Etf(
                ticker=row["ticker"].strip().upper(),
                name=row["name"].strip(),
                category=EtfCategory(row["category"].strip()),
                tracks=row["tracks"].strip() or None,
            )
            for row in csv.DictReader(f)
        ]


@cache
def sp500() -> tuple[IndexMember, ...]:
    return tuple(read_index(bundled_data("universe") / "sp500.csv"))


@cache
def core_etfs() -> tuple[Etf, ...]:
    return tuple(read_etfs(bundled_data("universe") / "etfs.csv"))
