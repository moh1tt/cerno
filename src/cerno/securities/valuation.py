# SPDX-License-Identifier: AGPL-3.0-or-later
"""Load what the Valuation tab needs, point in time (CLAUDE.md rule 5).

Multiples history: each week's last close and market cap, with TTM fundamentals and the
balance sheet *as first reported* and public by that day's close. First reports never use
later information, so the history has no lookahead. The DCF inputs use the latest filed
values as of `as_of` (restatements applied), like the key stats.
"""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from cerno.bars.store import BarRow, read_daily
from cerno.fundamentals.concept_map import Statement, concept_map
from cerno.fundamentals.store import Basis, Table, View, statement_table
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.schemas import Adjustment
from cerno.quant import stats as q
from cerno.quant import valuation as v
from cerno.securities.resolve import Found
from cerno.securities.stats import key_stats
from cerno.storage.duck import DuckDB

HISTORY_YEARS = 10
LOAD_YEARS = HISTORY_YEARS + v.BAND_YEARS
"""Bands are rolling five-year windows, so ten years of chart needs fifteen of data."""
QUARTERS = LOAD_YEARS * 4 + 8
GROWTH_YEARS = 5
LATEST_QUARTERS = (GROWTH_YEARS + 1) * 4
"""Enough fiscal years (quarters / 4 + 2) for the five-year growth rate."""
MULTIPLES = (v.PE, v.EV_EBITDA, v.EV_SALES, v.P_FCF)

FLOWS = {
    Statement.INCOME: ("revenue", "net_income_common", "net_income", "operating_income",
                       "interest_expense", "income_tax", "pretax_income"),
    Statement.CASH_FLOW: ("cfo", "capex", "depreciation_amortization"),
}  # fmt: skip
INSTANTS = ("cash", "short_term_investments", "short_term_debt", "long_term_debt")


@dataclass(frozen=True, slots=True)
class Fundamentals:
    """TTM flows and latest balance-sheet values, by item id (None when unknown)."""

    values: dict[str, float | None]

    def get(self, item: str) -> float | None:
        return self.values.get(item)

    @property
    def net_income(self) -> float | None:
        ni = self.get("net_income_common")
        return ni if ni is not None else self.get("net_income")

    @property
    def ebitda(self) -> float | None:
        op = self.get("operating_income")
        if op is None:
            return None
        return op + (self.get("depreciation_amortization") or 0.0)

    @property
    def fcf(self) -> float | None:
        cfo = self.get("cfo")
        return None if cfo is None else cfo - (self.get("capex") or 0.0)

    @property
    def debt(self) -> float | None:
        parts = [self.get("short_term_debt"), self.get("long_term_debt")]
        return None if all(p is None for p in parts) else sum(p or 0.0 for p in parts)

    @property
    def cash(self) -> float | None:
        parts = [self.get("cash"), self.get("short_term_investments")]
        return None if all(p is None for p in parts) else sum(p or 0.0 for p in parts)


@dataclass(frozen=True, slots=True)
class MultiplePoint:
    day: date
    value: float | None
    band: v.BandPoint


@dataclass(frozen=True, slots=True)
class MultipleHistory:
    metric_id: str
    points: list[MultiplePoint]
    current: float | None
    percentile_5y: float | None
    percentile_10y: float | None


@dataclass(frozen=True, slots=True)
class DcfDefaults:
    revenue: float | None
    fcff: float | None
    margin: float | None
    growth: float
    growth_source: str
    """"history" (5-year revenue CAGR, clamped) or "default"."""
    growth_5y: float | None
    debt: float
    cash: float
    shares: float | None
    beta: float
    risk_free: float
    cost_of_debt: float
    tax_rate: float
    wacc: float
    terminal_growth: float
    implied_growth: float | None
    """Reverse DCF at these defaults."""


@dataclass(frozen=True, slots=True)
class Valuation:
    as_of: date | None
    price: float | None
    market_cap: float | None
    enterprise_value: float | None
    multiples: list[MultipleHistory] = field(default_factory=list)
    dcf: DcfDefaults | None = None


Dated = list[tuple[datetime, q.Quarter]]


def _cells(table: Table, item: str) -> Dated:
    return [
        (c.filed_at, q.Quarter(p.start, p.end, c.value))
        for p, c in zip(table.periods, table.rows.get(item, []), strict=False)
        if c is not None
    ]


def _instants(table: Table, item: str) -> list[tuple[datetime, date, float]]:
    return [
        (c.filed_at, p.end, c.value)
        for p, c in zip(table.periods, table.rows.get(item, []), strict=False)
        if c is not None
    ]


@dataclass(frozen=True, slots=True)
class _Source:
    quarterly: dict[str, Dated]
    annual: dict[str, Dated]
    instants: dict[str, list[tuple[datetime, date, float]]]

    def events(self) -> list[datetime]:
        stamps = {t for rows in (*self.quarterly.values(), *self.annual.values()) for t, _ in rows}
        stamps |= {t for rows in self.instants.values() for t, _, _ in rows}
        return sorted(stamps)

    def known(self, cutoff: datetime) -> Fundamentals:
        values: dict[str, float | None] = {}
        for item in self.quarterly:
            qs = [x for t, x in self.quarterly[item] if t <= cutoff]
            ys = [x for t, x in self.annual[item] if t <= cutoff]
            values[item] = q.trailing(qs, ys)
        for item, rows in self.instants.items():
            seen = [(end, val) for t, end, val in rows if t <= cutoff]
            values[item] = max(seen)[1] if seen else None
        return Fundamentals(values)


def _source(duck: DuckDB, issuer_id: str, as_of: datetime, basis: Basis, quarters: int) -> _Source:
    cmap = concept_map()
    years = quarters // 4 + 2
    quarterly: dict[str, Dated] = {}
    annual: dict[str, Dated] = {}
    for statement, items in FLOWS.items():
        tq = statement_table(
            duck, issuer_id, cmap, statement, View.QUARTERLY, as_of, quarters, basis
        )
        ta = statement_table(duck, issuer_id, cmap, statement, View.ANNUAL, as_of, years, basis)
        for item in items:
            quarterly[item] = _cells(tq, item)
            annual[item] = _cells(ta, item)
    bs = statement_table(
        duck, issuer_id, cmap, Statement.BALANCE, View.QUARTERLY, as_of, quarters, basis
    )
    return _Source(quarterly, annual, {item: _instants(bs, item) for item in INSTANTS})


def _weekly(bars: Sequence[BarRow]) -> list[BarRow]:
    """Each ISO week's last session."""
    out: dict[tuple[int, int], BarRow] = {}
    for bar in bars:
        out[bar.day.isocalendar()[:2]] = bar
    return list(out.values())


def _close(day: date) -> datetime:
    return datetime.combine(day, time(16), NEW_YORK)


def _multiples(f: Fundamentals, market_cap: float | None) -> dict[str, float | None]:
    ev = v.enterprise_value(market_cap, f.debt, f.cash)
    return {
        v.PE.id: v.ratio(market_cap, f.net_income),
        v.EV_EBITDA.id: v.ratio(ev, f.ebitda),
        v.EV_SALES.id: v.ratio(ev, f.get("revenue")),
        v.P_FCF.id: v.ratio(market_cap, f.fcf),
    }


def history(source: _Source, bars: Sequence[BarRow], last: date) -> list[MultipleHistory]:
    weeks = [b for b in _weekly(bars) if b.market_cap is not None]
    events = source.events()
    snapshots = [source.known(t) for t in events]
    series: dict[str, list[float | None]] = {m.id: [] for m in MULTIPLES}
    for bar in weeks:
        i = bisect.bisect_right(events, _close(bar.day))
        f = snapshots[i - 1] if i else Fundamentals({})
        for metric_id, value in _multiples(f, bar.market_cap).items():
            series[metric_id].append(value)
    days = [b.day for b in weeks]
    shown_from = last - timedelta(days=round(HISTORY_YEARS * 365.25))
    five = last - timedelta(days=round(5 * 365.25))
    out = []
    for m in MULTIPLES:
        values = series[m.id]
        bands = v.bands(days, values)
        points = [
            MultiplePoint(d, x, b)
            for d, x, b in zip(days, values, bands, strict=True)
            if d >= shown_from
        ]
        current = values[-1] if values else None
        out.append(MultipleHistory(
            m.id, points, current,
            v.percentile(current, [p.value for p in points if p.day >= five]),
            v.percentile(current, [p.value for p in points]),
        ))  # fmt: skip
    return out


def _growth(source: _Source) -> float | None:
    years = sorted((x.end, x.value) for _, x in source.annual["revenue"])
    if len(years) < 2:
        return None
    end, last = years[-1]
    base = [(e, val) for e, val in years if 4.5 <= (end - e).days / 365.25 <= 5.5]
    if base:
        return v.cagr(base[-1][1], last, (end - base[-1][0]).days / 365.25)
    first_end, first = years[0]
    span = (end - first_end).days / 365.25
    return v.cagr(first, last, span) if span >= 2.5 else None


def dcf_defaults(
    latest: _Source, cutoff: datetime, market_cap: float | None, shares: float | None,
    beta: float | None, risk_free: float,
) -> DcfDefaults:  # fmt: skip
    f = latest.known(cutoff)
    tax = v.tax_rate(f.get("income_tax"), f.get("pretax_income"))
    debt = f.debt or 0.0
    cash = f.cash or 0.0
    rd = v.cost_of_debt(f.get("interest_expense"), debt, risk_free)
    b = beta if beta is not None else 1.0
    rate = v.wacc(market_cap or 0.0, debt, b, risk_free, rd, tax)
    fcff = v.fcff(f.get("cfo"), f.get("capex"), f.get("interest_expense"), tax)
    revenue = f.get("revenue")
    margin = fcff / revenue if fcff is not None and revenue else None
    hist = _growth(latest)
    growth = v.clamp(hist, v.GROWTH_BOUNDS) if hist is not None else v.DEFAULT_GROWTH
    terminal = min(v.TERMINAL_GROWTH, risk_free)
    ev = v.enterprise_value(market_cap, debt, cash)
    implied = (
        v.reverse_dcf(ev, fcff, rate, terminal) if ev is not None and fcff is not None else None
    )
    return DcfDefaults(
        revenue, fcff, margin, growth, "history" if hist is not None else "default", hist,
        debt, cash, shares, b, risk_free, rd, tax, rate, terminal, implied,
    )  # fmt: skip


def valuation(duck: DuckDB, found: Found, as_of: datetime, risk_free: float) -> Valuation:
    stats = key_stats(duck, found, as_of)
    day = as_of.astimezone(NEW_YORK).date()
    start = day - timedelta(days=round(LOAD_YEARS * 365.25) + 7)
    bars = read_daily(duck, found.security_id, found.issuer_id, start, day, Adjustment.SPLIT)
    original = _source(duck, found.issuer_id, as_of, Basis.ORIGINAL, QUARTERS)
    latest = _source(duck, found.issuer_id, as_of, Basis.LATEST, LATEST_QUARTERS)
    market_cap = stats.values.get(q.MARKET_CAP.id)
    f = latest.known(as_of)
    ev = v.enterprise_value(market_cap, f.debt, f.cash)
    multiples = history(original, bars, day) if bars else []
    defaults = dcf_defaults(
        latest, as_of, market_cap, stats.values.get(q.SHARES.id), stats.values.get(q.BETA.id),
        risk_free,
    )  # fmt: skip
    return Valuation(stats.as_of, stats.price, market_cap, ev, multiples, defaults)
