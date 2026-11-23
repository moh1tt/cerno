# SPDX-License-Identifier: AGPL-3.0-or-later
"""The open XBRL concept map (MD-40): `data/fundamentals/xbrl_map.yaml`.

Each standardized item lists XBRL concepts in priority order; for one filing and period the
first concept reported wins. An item may also `derive` itself from two other items of the
same filing and period ("a - b" / "a + b") when no concept is reported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cerno.core.bundled import bundled_data

_CONCEPT = re.compile(r"^(us-gaap|ifrs-full|dei|srt):[A-Za-z0-9]+$")
_DERIVE = re.compile(r"^([a-z0-9_]+) ([+-]) ([a-z0-9_]+)$")


class Statement(StrEnum):
    INCOME = "income"
    BALANCE = "balance"
    CASH_FLOW = "cash_flow"


class PeriodKind(StrEnum):
    DURATION = "duration"
    INSTANT = "instant"


Unit = Literal["USD", "USD/shares", "shares"]


class ItemDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1)
    statement: Statement
    period: PeriodKind
    unit: Unit
    concepts: list[str] = Field(min_length=1)
    derive: str | None = None
    note: str | None = None

    @field_validator("concepts")
    @classmethod
    def _concepts(cls, value: list[str]) -> list[str]:
        bad = [c for c in value if not _CONCEPT.match(c)]
        if bad:
            raise ValueError(f"concepts must look like 'us-gaap:Name': {bad}")
        if len(set(value)) != len(value):
            raise ValueError("a concept is listed twice")
        return value

    @field_validator("derive")
    @classmethod
    def _derive(cls, value: str | None) -> str | None:
        if value is not None and not _DERIVE.match(value):
            raise ValueError('derive must be "item_a - item_b" or "item_a + item_b"')
        return value


class MapFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    items: list[ItemDef] = Field(min_length=1)


@dataclass(frozen=True, slots=True)
class Derivation:
    left: str
    op: Literal["+", "-"]
    right: str


@dataclass(frozen=True, slots=True)
class Item:
    id: str
    label: str
    statement: Statement
    period: PeriodKind
    unit: Unit
    concepts: tuple[str, ...]
    derive: Derivation | None
    note: str | None

    @property
    def per_share(self) -> bool:
        return self.unit != "USD"


class ConceptMap:
    def __init__(self, spec: MapFile) -> None:
        self.version = spec.version
        self.items: dict[str, Item] = {}
        for d in spec.items:
            if d.id in self.items:
                raise ValueError(f"duplicate item id: {d.id}")
            derivation = None
            if d.derive:
                found = _DERIVE.match(d.derive)
                assert found is not None  # validated above
                left, op, right = found.groups()
                derivation = Derivation(left, "+" if op == "+" else "-", right)
            self.items[d.id] = Item(
                d.id, d.label, d.statement, d.period, d.unit, tuple(d.concepts), derivation, d.note
            )
        for item in self.items.values():
            if item.derive is None:
                continue
            for ref in (item.derive.left, item.derive.right):
                other = self.items.get(ref)
                if other is None:
                    raise ValueError(f"{item.id}: derive refers to unknown item {ref}")
                if ref == item.id or other.derive is not None:
                    raise ValueError(f"{item.id}: derive must use items that aren't derived")
                if (other.period, other.unit) != (item.period, item.unit):
                    raise ValueError(f"{item.id}: derive mixes periods or units ({ref})")
        self.concepts: frozenset[str] = frozenset(
            c for item in self.items.values() for c in item.concepts
        )

    def statement(self, statement: Statement) -> list[Item]:
        return [i for i in self.items.values() if i.statement is statement]


def load_concept_map(root: Path | None = None) -> ConceptMap:
    path = (root or bundled_data("fundamentals")) / "xbrl_map.yaml"
    with path.open(encoding="utf-8") as f:
        return ConceptMap(MapFile.model_validate(yaml.safe_load(f)))


@cache
def concept_map() -> ConceptMap:
    return load_concept_map()
