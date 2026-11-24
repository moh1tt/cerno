# SPDX-License-Identifier: AGPL-3.0-or-later
"""Load what the key stats need, point in time (CLAUDE.md rule 5): bars up to `as_of`'s
New York date, filings public by `as_of`, corporate actions with ex-dates by then."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from cerno.bars.store import BarRow, read_daily
from cerno.fundamentals.concept_map import Statement, concept_map
from cerno.fundamentals.store import View, shares_history, statement_table
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.schemas import Adjustment
from cerno.quant import stats as q
from cerno.securities.resolve import Found, lookup
from cerno.storage.duck import DuckDB

HISTORY = timedelta(days=2 * 366 + 14)
"""Enough daily bars for two years of weekly returns."""
BENCHMARK = "SPY"
STATS = (
    q.MARKET_CAP, q.SHARES, q.PE_TTM, q.PS_TTM, q.DIV_YIELD, q.BETA, q.LOW_52W, q.HIGH_52W,
    q.ADV,
)  # fmt: skip
"""In display order."""


@dataclass(frozen=True, slots=True)
class KeyStats:
    as_of: date | None
    """Date of the last close the stats use (None without prices)."""
    price: float | None
    values: dict[str, float | None] = field(default_factory=dict)
    """Metric id → value; None when it can't be computed from what's stored."""


def _periods(
    duck: DuckDB, issuer_id: str, view: View, as_of: datetime
) -> dict[str, list[q.Quarter]]:
    table = statement_table(duck, issuer_id, concept_map(), Statement.INCOME, view, as_of, 8)
    return {
        item: [
            q.Quarter(p.start, p.end, c.value)
            for p, c in zip(table.periods, table.rows.get(item, []), strict=False)
            if c is not None
        ]
        for item in ("eps_diluted", "revenue")
    }


def _actions(
    duck: DuckDB, security_id: str, day: date
) -> tuple[list[q.Dividend], list[tuple[date, float]]]:
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT ex_date, kind, ratio, amount FROM corporate_action "
            "WHERE security_id = ? AND ex_date <= ? ORDER BY ex_date",
            [security_id, day],
        ).fetchall()
    dividends = [q.Dividend(r[0], float(r[3])) for r in rows if r[1] == "dividend" and r[3]]
    splits = [(r[0], float(r[2])) for r in rows if r[1] == "split" and r[2]]
    return dividends, splits


def _weekly(rows: list[BarRow]) -> dict[date, float]:
    return q.weekly_returns([r.day for r in rows], [r.close for r in rows])


def key_stats(duck: DuckDB, found: Found, as_of: datetime) -> KeyStats:
    day = as_of.astimezone(NEW_YORK).date()
    start = day - HISTORY
    bars = read_daily(duck, found.security_id, found.issuer_id, start, day, Adjustment.SPLIT)
    shares = shares_history(duck, found.issuer_id, as_of)
    values: dict[str, float | None] = dict.fromkeys(m.id for m in STATS)
    values[q.SHARES.id] = shares[-1][1] if shares else None
    if not bars:
        return KeyStats(None, None, values)

    last = bars[-1]
    price = last.close
    values[q.MARKET_CAP.id] = last.market_cap
    span = q.range_52w([r.day for r in bars], [r.high for r in bars], [r.low for r in bars])
    if span:
        values[q.LOW_52W.id], values[q.HIGH_52W.id] = span
    values[q.ADV.id] = q.adv([r.volume for r in bars])
    quarters = _periods(duck, found.issuer_id, View.QUARTERLY, as_of)
    years = _periods(duck, found.issuer_id, View.ANNUAL, as_of)
    eps = q.trailing(quarters["eps_diluted"], years["eps_diluted"])
    revenue = q.trailing(quarters["revenue"], years["revenue"])
    values[q.PE_TTM.id] = q.pe_ttm(price, eps)
    values[q.PS_TTM.id] = q.ps_ttm(last.market_cap, revenue)
    dividends, splits = _actions(duck, found.security_id, day)
    values[q.DIV_YIELD.id] = q.dividend_yield(price, dividends, splits, last.day)

    market = lookup(duck, BENCHMARK)
    if market is not None and market.security_id != found.security_id:
        total = read_daily(duck, found.security_id, None, start, day, Adjustment.TOTAL)
        spy = read_daily(duck, market.security_id, None, start, day, Adjustment.TOTAL)
        values[q.BETA.id] = q.beta(_weekly(total), _weekly(spy))
    return KeyStats(last.day, price, values)
