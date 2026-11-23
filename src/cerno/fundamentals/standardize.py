# SPDX-License-Identifier: AGPL-3.0-or-later
"""As-reported XBRL facts → standardized line items (MD-40, MD-42).

Facts are grouped by filing and period. Within a group, each item takes the first concept
in its map entry that the filing reports, else its derivation. A 10-K repeats last year's
numbers as comparatives; those stay separate rows (same period, later `filed_at`), which is
how restatements become visible point-in-time.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from cerno.fundamentals.concept_map import ConceptMap, Item, PeriodKind
from cerno.plugin_sdk.schemas import FundamentalFact, PeriodType

DERIVED = "derived"
ANNUAL_FORMS = ("10-K", "20-F", "40-F")
"""Annual values only from annual reports (and their amendments, e.g. 10-K/A, 10-KT): some
10-Qs add trailing-twelve-month columns that look like years."""


@dataclass(frozen=True, slots=True)
class StdFact:
    item: str
    period_type: PeriodType
    period_start: date | None
    period_end: date
    value: float
    unit: str
    filed_at: datetime
    accession: str | None
    form: str | None
    source: str
    """The XBRL concept the value came from, or "derived"."""

    @property
    def derived(self) -> bool:
        return self.source == DERIVED


def _unit_fits(item: Item, unit: str) -> bool:
    if item.unit == "shares":
        return unit == "shares"
    if item.unit == "USD/shares":
        return unit.endswith("/shares")
    return len(unit) == 3 and unit.isalpha() and unit.isupper()  # a currency


def _period_fits(item: Item, period: PeriodType) -> bool:
    if item.period is PeriodKind.INSTANT:
        return period is PeriodType.INSTANT
    return period in (PeriodType.ANNUAL, PeriodType.QUARTERLY, PeriodType.YTD)


def _fiscal_year_value(f: FundamentalFact) -> bool:
    return (
        f.period_type is not PeriodType.ANNUAL or f.form is None or f.form.startswith(ANNUAL_FORMS)
    )


def standardize(facts: Iterable[FundamentalFact], cmap: ConceptMap) -> list[StdFact]:
    groups: dict[tuple[str, PeriodType, date | None, date], dict[str, list[FundamentalFact]]] = (
        defaultdict(lambda: defaultdict(list))
    )
    for f in facts:
        if f.concept not in cmap.concepts or not _fiscal_year_value(f):
            continue
        filing = f.accession or f.filed_at.isoformat()
        groups[(filing, f.period_type, f.period_start, f.period_end)][f.concept].append(f)

    out: list[StdFact] = []
    for (_, period, start, end), by_concept in groups.items():
        found: dict[str, StdFact] = {}
        for item in cmap.items.values():
            if not _period_fits(item, period):
                continue
            for concept in item.concepts:
                usable = [f for f in by_concept.get(concept, ()) if _unit_fits(item, f.unit)]
                if usable:
                    f = min(usable, key=lambda x: (x.unit != "USD", x.unit))  # USD first
                    found[item.id] = StdFact(
                        item.id, f.period_type, f.period_start, f.period_end, f.value, f.unit,
                        f.filed_at, f.accession, f.form, concept,
                    )  # fmt: skip
                    break
        for item in cmap.items.values():
            d = item.derive
            if d is None or item.id in found:
                continue
            left, right = found.get(d.left), found.get(d.right)
            if left is None or right is None or left.unit != right.unit:
                continue
            value = left.value + right.value if d.op == "+" else left.value - right.value
            found[item.id] = StdFact(
                item.id, left.period_type, start, end, value, left.unit,
                max(left.filed_at, right.filed_at), left.accession, left.form, DERIVED,
            )  # fmt: skip
        out.extend(found.values())
    return out
