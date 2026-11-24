# SPDX-License-Identifier: AGPL-3.0-or-later
"""Load what the Cerno Snapshot (EQ-2) needs, point in time (CLAUDE.md rule 5): bars up to
`as_of`'s New York date and filings public by `as_of`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from cerno.bars.store import BarRow, read_daily
from cerno.fundamentals.concept_map import Statement, concept_map
from cerno.fundamentals.store import View, statement_table
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.schemas import Adjustment
from cerno.quant import insights as qi
from cerno.quant import stats as q
from cerno.securities.resolve import Found, lookup
from cerno.securities.stats import BENCHMARK, HISTORY
from cerno.storage.duck import DuckDB


@dataclass(frozen=True, slots=True)
class Snapshot:
    as_of: date | None
    insights: list[qi.Insight]


def _year_return(rows: list[BarRow]) -> float | None:
    """Close at the last bar over the close at the last bar a year (or more) before it."""
    if not rows:
        return None
    since = rows[-1].day - q.YEAR
    base = next((r for r in reversed(rows) if r.day <= since), None)
    if base is None or base.close <= 0:
        return None
    return rows[-1].close / base.close - 1


def _quarters(duck: DuckDB, issuer_id: str, as_of: datetime) -> list[qi.QuarterValues]:
    table = statement_table(
        duck, issuer_id, concept_map(), Statement.INCOME, View.QUARTERLY, as_of, 8
    )
    revenue = table.rows.get("revenue", [])
    gross = table.rows.get("gross_profit", [])
    out: list[qi.QuarterValues] = []
    for i, p in enumerate(table.periods):
        r = revenue[i] if i < len(revenue) else None
        g = gross[i] if i < len(gross) else None
        out.append(qi.QuarterValues(p.end, r.value if r else None, g.value if g else None))
    return out


def snapshot(duck: DuckDB, found: Found, as_of: datetime) -> Snapshot:
    day = as_of.astimezone(NEW_YORK).date()
    start = day - HISTORY
    bars = read_daily(duck, found.security_id, found.issuer_id, start, day, Adjustment.SPLIT)
    if not bars:
        return Snapshot(None, [])
    closes = [r.close for r in bars]
    candidates: list[qi.Insight | None] = [
        qi.trend(closes),
        qi.momentum(closes),
        qi.volume_spike(bars[-1].day, [r.volume for r in bars]),
    ]
    span = q.range_52w([r.day for r in bars], [r.high for r in bars], [r.low for r in bars])
    if span:
        candidates.append(qi.range_position(closes[-1], *span))

    market = lookup(duck, BENCHMARK)
    if market is not None and market.security_id != found.security_id:
        mine = _year_return(read_daily(duck, found.security_id, None, start, day, Adjustment.TOTAL))
        theirs = _year_return(
            read_daily(duck, market.security_id, None, start, day, Adjustment.TOTAL)
        )
        if mine is not None and theirs is not None:
            candidates.append(qi.relative_return(mine, theirs, BENCHMARK))

    quarters = _quarters(duck, found.issuer_id, as_of)
    candidates += [qi.revenue_growth(quarters), qi.margin_change(quarters)]
    return Snapshot(bars[-1].day, qi.pick(candidates))
