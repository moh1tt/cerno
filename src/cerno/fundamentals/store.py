# SPDX-License-Identifier: AGPL-3.0-or-later
"""Standardized fundamentals in DuckDB: write per issuer, read point-in-time (MD-42, MD-44).

Reads take `as_of`: only rows with `filed_at <= as_of` exist. For each item and period the
latest such filing's value is shown; a cell is `restated` when it differs from the first
value reported for that period. Quarterly views add Q4 for flow items (USD) as the fiscal
year minus its three reported quarters, marked `derived`. The TTM view sums the four
quarters ending at each quarter end (methodology §1.2), and `Basis.ORIGINAL` shows every
period as first reported instead of with later restatements.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from math import isclose

import duckdb

from cerno.fundamentals.concept_map import ConceptMap, Item, PeriodKind, Statement
from cerno.fundamentals.standardize import DERIVED, StdFact
from cerno.jobs.universe import stage_rows
from cerno.plugin_sdk.schemas import PeriodType, SharesOutstanding
from cerno.quant.stats import Quarter, ttm
from cerno.storage.duck import DuckDB

RESTATED_TOLERANCE = 1e-6
"""Relative difference below which a re-reported value counts as unchanged."""
QUARTER_SLACK = timedelta(days=7)
"""52/53-week fiscal calendars: quarters may start a few days before the fiscal year."""


class View(StrEnum):
    ANNUAL = "annual"
    QUARTERLY = "quarterly"
    TTM = "ttm"
    """Trailing twelve months at each quarter end; balance sheets as quarterly."""


class Basis(StrEnum):
    LATEST = "latest"
    """Each period's latest filed value: restatements applied (standardized view)."""
    ORIGINAL = "original"
    """Each period as first reported (as-reported view)."""


@dataclass(frozen=True, slots=True)
class Cell:
    value: float
    unit: str
    filed_at: datetime
    first_filed_at: datetime
    accession: str | None
    form: str | None
    source: str
    provider: str
    restated: bool

    @property
    def derived(self) -> bool:
        return self.source == DERIVED


@dataclass(frozen=True, slots=True)
class Period:
    end: date
    start: date | None


@dataclass(frozen=True, slots=True)
class Table:
    periods: list[Period]
    rows: dict[str, list[Cell | None]]
    """Item id → one cell per period (None where not reported)."""


# --- write -----------------------------------------------------------------------------


def _replace_facts(
    cur: duckdb.DuckDBPyConnection, issuer_id: str, provider: str, facts: Sequence[StdFact]
) -> None:
    cur.execute(
        "DELETE FROM fundamental_fact WHERE issuer_id = ? AND provider = ?",
        [issuer_id, provider],
    )
    if not facts:
        return
    stage_rows(
        cur,
        "stage_fact",
        "concept VARCHAR, period_type VARCHAR, period_start DATE, period_end DATE, "
        "value DOUBLE, unit VARCHAR, filed_at TIMESTAMPTZ, accession VARCHAR, "
        "form VARCHAR, source_concept VARCHAR",
        [
            (f.item, f.period_type.value, f.period_start, f.period_end, f.value,
             f.unit, f.filed_at, f.accession, f.form, f.source)
            for f in facts
        ],
    )  # fmt: skip
    cur.execute(
        "INSERT INTO fundamental_fact (issuer_id, concept, period_type, period_start, "
        "period_end, value, unit, filed_at, accession, form, source_concept, provider) "
        "SELECT ?, concept, period_type, period_start, period_end, value, unit, "
        "filed_at, accession, form, source_concept, ? FROM stage_fact",
        [issuer_id, provider],
    )


def write_fundamentals(
    duck: DuckDB,
    issuer_id: str,
    provider: str,
    facts: Sequence[StdFact],
    shares: Sequence[SharesOutstanding],
    now: datetime,
) -> None:
    """Replace this provider's facts and share counts for one issuer (providers send the
    full history every time), and stamp the fetch."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            _replace_facts(cur, issuer_id, provider, facts)
            cur.execute(
                "DELETE FROM shares_outstanding WHERE issuer_id = ? AND provider = ?",
                [issuer_id, provider],
            )
            if shares:
                stage_rows(
                    cur,
                    "stage_shares",
                    "as_of DATE, shares DOUBLE, filed_at TIMESTAMPTZ",
                    [(s.as_of, s.shares, s.filed_at) for s in shares],
                )
                cur.execute(
                    "INSERT INTO shares_outstanding (issuer_id, as_of, shares, filed_at, provider) "
                    "SELECT ?, as_of, shares, filed_at, ? FROM stage_shares",
                    [issuer_id, provider],
                )
            cur.execute(
                "UPDATE issuer SET fundamentals_at = ?, fundamentals_provider = ? WHERE id = ?",
                [now, provider if facts else None, issuer_id],
            )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


def write_overlay(
    duck: DuckDB, issuer_id: str, by_provider: Mapping[str, Sequence[StdFact]], now: datetime
) -> None:
    """Replace gap-filling statements (MD-41) from each provider given, and stamp the
    overlay fetch; the SEC fetch time is left alone."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            for provider, facts in by_provider.items():
                _replace_facts(cur, issuer_id, provider, facts)
            cur.execute(
                "UPDATE issuer SET overlay_at = ?, overlay_provider = ? WHERE id = ?",
                [now, next(iter(by_provider), None), issuer_id],
            )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


# --- read ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Row:
    item: str
    period_type: PeriodType
    start: date | None
    end: date
    value: float
    unit: str
    filed_at: datetime
    accession: str | None
    form: str | None
    source: str
    provider: str


def _utc(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, UTC)


def load_rows(duck: DuckDB, issuer_id: str, items: Iterable[str], as_of: datetime) -> list[_Row]:
    with duck.cursor() as cur:
        found = cur.execute(
            # epoch(): TIMESTAMPTZ results would need pytz.
            "SELECT concept, period_type, period_start, period_end, value, unit, "
            "epoch(filed_at), accession, form, source_concept, provider "
            "FROM fundamental_fact WHERE issuer_id = ? AND list_contains(?, concept) "
            "AND filed_at <= ? AND value IS NOT NULL",
            [issuer_id, list(items), as_of],
        ).fetchall()
    return [
        _Row(str(r[0]), PeriodType(r[1]), r[2], r[3], float(r[4]), str(r[5] or ""),
             _utc(float(r[6])), r[7], r[8], str(r[9] or ""), str(r[10]))
        for r in found
    ]  # fmt: skip


PROVIDER_PRIORITY = ("sec_edgar", "demo")
"""As-reported filings first; other providers (FMP…) only fill periods these lack (MD-41)."""

Span = tuple[date | None, date]


def _rank(provider: str) -> int:
    return PROVIDER_PRIORITY.index(provider) if provider in PROVIDER_PRIORITY else 99


def _known(
    rows: Iterable[_Row], basis: Basis = Basis.LATEST
) -> dict[tuple[str, PeriodType, date], tuple[date | None, Cell]]:
    """Per (item, period kind, period end): the best provider's latest value as of the read
    (or its first, for `Basis.ORIGINAL`), flagged if the two differ. Keyed by end, not start:
    some providers don't send period starts."""
    history: dict[tuple[str, PeriodType, date], list[_Row]] = defaultdict(list)
    for r in rows:
        history[(r.item, r.period_type, r.end)].append(r)
    out = {}
    for key, versions in history.items():
        best = min(_rank(r.provider) for r in versions)
        mine = sorted(
            (r for r in versions if _rank(r.provider) == best),
            key=lambda r: (r.filed_at, r.provider, r.accession or ""),
        )
        first, last = mine[0], mine[-1]
        restated = not isclose(first.value, last.value, rel_tol=RESTATED_TOLERANCE)
        start = next((r.start for r in reversed(mine) if r.start is not None), None)
        shown = first if basis is Basis.ORIGINAL else last
        out[key] = (start, Cell(
            shown.value, shown.unit, shown.filed_at, first.filed_at, shown.accession, shown.form,
            shown.source, shown.provider, restated,
        ))  # fmt: skip
    return out


def _derived(value: float, base: Cell, parts: Sequence[Cell]) -> Cell:
    """A computed cell: public once its last input is, restated if any input was."""
    return Cell(
        value=value,
        unit=base.unit,
        filed_at=max(c.filed_at for c in parts),
        first_filed_at=max(c.first_filed_at for c in parts),
        accession=base.accession,
        form=base.form,
        source=DERIVED,
        provider=base.provider,
        restated=any(c.restated for c in parts),
    )


def _near(a: date | None, b: date | None) -> bool:
    return a is not None and b is not None and abs((a - b).days) <= QUARTER_SLACK.days


def _from_ytd(item: Item, ytd: dict[Span, Cell], quarters: dict[Span, Cell]) -> dict[Span, Cell]:
    """Quarters filed only year to date (most 10-Q cash flows): the six- or nine-month value
    minus the previous cumulative value of the same fiscal year."""
    if item.per_share:
        return {}
    reported = {end for _, end in quarters}
    out: dict[Span, Cell] = {}
    for (start, end), cum in ytd.items():
        if start is None or end in reported:
            continue
        earlier = [
            (e, c)
            for (s, e), c in [*ytd.items(), *quarters.items()]
            if _near(s, start) and e < end and c.unit == cum.unit
        ]
        if not earlier:
            continue
        prev_end, prev = max(earlier, key=lambda x: x[0])
        out[(prev_end + timedelta(days=1), end)] = _derived(
            cum.value - prev.value, cum, [cum, prev]
        )
    return out


def _q4(item: Item, annual: dict[Span, Cell], quarters: dict[Span, Cell]) -> dict[Span, Cell]:
    """Fiscal year minus its three quarters, for years whose Q4 isn't reported."""
    if item.per_share or item.period is not PeriodKind.DURATION:
        return {}
    out: dict[Span, Cell] = {}
    ends = {end for _, end in quarters}
    for (start, end), year in annual.items():
        if start is None or end in ends:
            continue
        inside = [
            (k, c) for k, c in quarters.items()
            if k[0] is not None and k[0] >= start - QUARTER_SLACK and k[1] < end
        ]  # fmt: skip
        if len(inside) != 3 or any(c.unit != year.unit for _, c in inside):
            continue
        last_end = max(k[1] for k, _ in inside)
        parts = [year, *(c for _, c in inside)]
        value = year.value - sum(c.value for _, c in inside)
        out[(last_end + timedelta(days=1), end)] = _derived(value, year, parts)
    return out


def statement_table(
    duck: DuckDB,
    issuer_id: str,
    cmap: ConceptMap,
    statement: Statement,
    view: View,
    as_of: datetime,
    limit: int = 12,
    basis: Basis = Basis.LATEST,
) -> Table:
    """One statement as known on `as_of`: newest period first, at most `limit` periods.

    Columns are period ends: fiscal years, or quarters plus derived Q4s (TTM: the same quarter
    ends). Balance sheets show the instants at those same ends.
    """
    if view is View.TTM:
        by_quarter = statement_table(
            duck, issuer_id, cmap, statement, View.QUARTERLY, as_of, limit + 3, basis
        )
        if statement is Statement.BALANCE:
            return Table(
                by_quarter.periods[:limit], {k: v[:limit] for k, v in by_quarter.rows.items()}
            )
        return _trailing(by_quarter, cmap, limit)
    items = cmap.statement(statement)
    durations = {i.id for i in cmap.items.values() if i.period is PeriodKind.DURATION}
    known = _known(load_rows(duck, issuer_id, durations | {i.id for i in items}, as_of), basis)

    def spans(item_id: str, kind: PeriodType) -> dict[Span, Cell]:
        return {(sc[0], k[2]): sc[1] for k, sc in known.items() if k[0] == item_id and k[1] is kind}

    starts: dict[date, date | None] = {}
    columns: dict[str, dict[date, Cell]] = {}
    for item in cmap.items.values():
        if item.period is PeriodKind.INSTANT:
            if item.statement is statement:
                instants = spans(item.id, PeriodType.INSTANT)
                columns[item.id] = {end: c for (_, end), c in instants.items()}
            continue
        annual = spans(item.id, PeriodType.ANNUAL)
        if view is View.ANNUAL:
            chosen = annual
        else:
            quarters = spans(item.id, PeriodType.QUARTERLY)
            quarters = {**_from_ytd(item, spans(item.id, PeriodType.YTD), quarters), **quarters}
            chosen = {**quarters, **_q4(item, annual, quarters)}
        for start, end in chosen:  # every duration item defines the period ends
            if end not in starts or (start is not None and (starts[end] or end) > start):
                starts[end] = start
        if statement is Statement.BALANCE and view is View.QUARTERLY:
            for _, end in annual:  # a fiscal year end is also a quarter end
                starts.setdefault(end, None)
        if item.statement is statement:
            columns[item.id] = {e: c for (_, e), c in chosen.items()}

    ends = sorted({e for col in columns.values() for e in col if e in starts}, reverse=True)[:limit]
    periods = [Period(e, None if statement is Statement.BALANCE else starts[e]) for e in ends]
    rows = {item.id: [columns.get(item.id, {}).get(e) for e in ends] for item in items}
    return Table(periods, rows)


def _trailing(quarters: Table, cmap: ConceptMap, limit: int) -> Table:
    """TTM at each quarter end: the four quarters ending there when contiguous and spanning
    about a year (`cerno.quant.stats.ttm`); share counts are averaged, not summed."""
    periods = quarters.periods
    shown = min(limit, max(len(periods) - 3, 0))
    rows: dict[str, list[Cell | None]] = {}
    for item_id, cells in quarters.rows.items():
        item = cmap.items[item_id]
        out: list[Cell | None] = []
        for i in range(shown):
            window = [(p, c) for p, c in zip(periods[i : i + 4], cells[i : i + 4], strict=True)]
            parts = [c for _, c in window if c is not None]
            if len(parts) < 4:
                out.append(None)
                continue
            total = ttm([Quarter(p.start, p.end, c.value) for p, c in window if c is not None])
            if total is None:
                out.append(None)
                continue
            out.append(_derived(total / 4 if item.unit == "shares" else total, parts[0], parts))
        rows[item_id] = out
    spans = [Period(periods[i].end, periods[i + 3].start) for i in range(shown)]
    return Table(spans, rows)


def shares_history(duck: DuckDB, issuer_id: str, as_of: datetime) -> list[tuple[date, float]]:
    """Cover-page shares outstanding known on `as_of` (latest filing per date)."""
    with duck.cursor() as cur:
        found = cur.execute(
            "SELECT as_of, arg_max(shares, filed_at) FROM shares_outstanding "
            "WHERE issuer_id = ? AND (filed_at IS NULL OR filed_at <= ?) "
            "GROUP BY as_of ORDER BY as_of",
            [issuer_id, as_of],
        ).fetchall()
    return [(r[0], float(r[1])) for r in found]
