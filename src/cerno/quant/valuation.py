# SPDX-License-Identifier: AGPL-3.0-or-later
"""Valuation (methodology §8; EQ-30, EQ-32, EQ-33): multiples and their history bands, WACC,
the 3-stage DCF and the reverse DCF.

The interactive DCF is mirrored in `web/src/ticker/dcf.ts` (CLAUDE.md rule 7); both are
checked against `web/src/ticker/dcf-cases.json`, which `tests/test_valuation.py` regenerates
and compares.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from cerno.quant.registry import Metric, Unit, register

ERP = 0.05
"""Equity risk premium (methodology §8)."""
DEFAULT_RISK_FREE = 0.0425
"""Used only when no 10-year Treasury yield is available (no FRED key); shown as a default."""
DEFAULT_TAX = 0.21
"""US federal statutory rate, when the effective rate can't be computed."""
TAX_BOUNDS = (0.0, 0.35)
DEBT_SPREAD = 0.015
"""Cost of debt over the risk-free rate when interest expense / debt can't be computed."""
COST_OF_DEBT_BOUNDS = (0.01, 0.15)
DEFAULT_GROWTH = 0.05
GROWTH_BOUNDS = (-0.10, 0.40)
TERMINAL_GROWTH = 0.025
EXPLICIT_YEARS = 5
"""Years 1-5 grow at the user's rate; years 6-10 fade linearly to terminal growth."""
YEARS = 10
MIN_SPREAD = 0.005
"""WACC must exceed terminal growth by at least this for the Gordon value to be defined."""
BAND_YEARS = 5
BAND_MIN = timedelta(days=2 * 365)
"""A rolling band needs at least two years of history behind it."""
SOLVE_BOUNDS = (-0.5, 1.0)
SOLVE_TOLERANCE = 1e-7

EV = register(Metric(
    "enterprise_value", 1, "Enterprise value", Unit.USD,
    "Market cap + short-term debt + long-term debt - cash & equivalents - short-term "
    "investments (latest balance sheet public by the date)",
    "What buying the whole business would cost: equity plus debt, less cash.",
    "cerno.quant.valuation.enterprise_value",
))  # fmt: skip
PE = register(Metric(
    "pe_hist", 1, "P/E", Unit.RATIO,
    "Market cap / net income to common (TTM); none when earnings are zero or negative",
    "Price paid per dollar of earnings. Market cap over net income, so it isn't distorted "
    "by share splits across history.",
    "cerno.quant.valuation.ratio",
))  # fmt: skip
EV_EBITDA = register(Metric(
    "ev_ebitda", 1, "EV/EBITDA", Unit.RATIO,
    "EV / (operating income + depreciation & amortization) (TTM); none when EBITDA <= 0",
    "Enterprise value per dollar of operating cash earnings, independent of capital structure.",
    "cerno.quant.valuation.ratio",
))  # fmt: skip
EV_SALES = register(Metric(
    "ev_sales", 1, "EV/Sales", Unit.RATIO,
    "EV / revenue (TTM)",
    "Enterprise value per dollar of sales; works for companies without profits.",
    "cerno.quant.valuation.ratio",
))  # fmt: skip
P_FCF = register(Metric(
    "p_fcf", 1, "P/FCF", Unit.RATIO,
    "Market cap / (cash from operations - capital expenditures) (TTM); none when FCF <= 0",
    "Price paid per dollar of free cash flow.",
    "cerno.quant.valuation.ratio",
))  # fmt: skip
BAND = register(Metric(
    "multiple_band", 1, "Historical band", Unit.RATIO,
    f"Rolling {BAND_YEARS}-year mean +/- 1 population standard deviation of the weekly "
    "multiple (at least two years of history)",
    "The multiple's usual range: where it has typically traded over the previous five years.",
    "cerno.quant.valuation.bands",
))  # fmt: skip
PERCENTILE = register(Metric(
    "multiple_percentile", 1, "Percentile", Unit.FRACTION,
    "Share of weekly values in the window (5 or 10 years) at or below the current value",
    "0% = the cheapest the stock has been on this measure in the window, 100% = the richest.",
    "cerno.quant.valuation.percentile",
))  # fmt: skip
WACC = register(Metric(
    "wacc", 1, "WACC", Unit.FRACTION,
    f"E/V * (r_f + beta * ERP) + D/V * r_d * (1 - t); ERP = {ERP:.1%}, r_f = 10-year Treasury, "
    "beta = 2-year weekly (shrunk), r_d = interest expense / debt, t = effective tax rate",
    "The return investors require on the whole business; the DCF's discount rate.",
    "cerno.quant.valuation.wacc",
))  # fmt: skip
DCF = register(Metric(
    "dcf_value", 1, "DCF value per share", Unit.USD,
    "FCFF_t = revenue_t * FCF margin; revenue grows at g for years 1-5, growth fades linearly "
    "to terminal g over years 6-10; TV = FCFF_10 * (1 + g_T) / (WACC - g_T); "
    "value = (sum FCFF_t / (1 + WACC)^t + TV / (1 + WACC)^10 - debt + cash) / shares",
    "What the business is worth today if it produces these cash flows, per share.",
    "cerno.quant.valuation.dcf",
))  # fmt: skip
REVERSE_DCF = register(Metric(
    "reverse_dcf_growth", 1, "Implied FCF growth", Unit.FRACTION,
    "g such that sum_{t=1..10} FCFF_0 (1+g)^t / (1+WACC)^t + TV / (1+WACC)^10 = EV, "
    "TV = FCFF_10 (1 + g_T) / (WACC - g_T); solved by bisection",
    "The yearly free-cash-flow growth over ten years that today's price assumes.",
    "cerno.quant.valuation.reverse_dcf",
))  # fmt: skip
FCFF = register(Metric(
    "fcff_ttm", 1, "Free cash flow to the firm (TTM)", Unit.USD,
    "Cash from operations - capital expenditures + interest expense * (1 - t)",
    "Cash the business generates for all its investors, before debt payments.",
    "cerno.quant.valuation.fcff",
))  # fmt: skip


def clamp(x: float, bounds: tuple[float, float]) -> float:
    return min(max(x, bounds[0]), bounds[1])


def ratio(numerator: float | None, denominator: float | None) -> float | None:
    """A multiple; none when either side is missing or the denominator isn't positive."""
    if numerator is None or denominator is None or denominator <= 0 or numerator <= 0:
        return None
    return numerator / denominator


def enterprise_value(
    market_cap: float | None, debt: float | None, cash: float | None
) -> float | None:
    if market_cap is None:
        return None
    return market_cap + (debt or 0.0) - (cash or 0.0)


def fcff(
    cfo: float | None, capex: float | None, interest: float | None, tax: float
) -> float | None:
    if cfo is None:
        return None
    return cfo - (capex or 0.0) + (interest or 0.0) * (1 - tax)


def tax_rate(income_tax: float | None, pretax: float | None) -> float:
    if income_tax is None or pretax is None or pretax <= 0:
        return DEFAULT_TAX
    return clamp(income_tax / pretax, TAX_BOUNDS)


def cost_of_debt(interest: float | None, debt: float | None, risk_free: float) -> float:
    if interest is None or not debt or debt <= 0 or interest <= 0:
        return clamp(risk_free + DEBT_SPREAD, COST_OF_DEBT_BOUNDS)
    return clamp(interest / debt, COST_OF_DEBT_BOUNDS)


def wacc(
    market_cap: float, debt: float, beta: float, risk_free: float, cost_debt: float, tax: float,
    erp: float = ERP,
) -> float:  # fmt: skip
    equity = max(market_cap, 0.0)
    debt = max(debt, 0.0)
    total = equity + debt
    if total == 0:
        return risk_free + beta * erp
    return equity / total * (risk_free + beta * erp) + debt / total * cost_debt * (1 - tax)


def cagr(first: float | None, last: float | None, years: float) -> float | None:
    if first is None or last is None or first <= 0 or last <= 0 or years <= 0:
        return None
    return float((last / first) ** (1 / years) - 1)


@dataclass(frozen=True, slots=True)
class DcfInputs:
    revenue: float
    """Base-year (TTM) revenue."""
    growth: float
    """Revenue growth, years 1-5."""
    margin: float
    """FCFF / revenue, held for all years."""
    wacc: float
    terminal_growth: float
    debt: float
    cash: float
    shares: float


@dataclass(frozen=True, slots=True)
class DcfResult:
    enterprise_value: float
    equity_value: float
    per_share: float
    terminal_share: float
    """Share of enterprise value from the terminal value."""
    fcff: tuple[float, ...]
    """Years 1-10."""


def growth_path(growth: float, terminal: float) -> list[float]:
    """Years 1-10: `growth` for 1-5, then linear steps reaching `terminal` in year 10."""
    fade = YEARS - EXPLICIT_YEARS
    return [growth] * EXPLICIT_YEARS + [
        growth + (terminal - growth) * k / fade for k in range(1, fade + 1)
    ]


def dcf(x: DcfInputs) -> DcfResult | None:
    if x.wacc - x.terminal_growth < MIN_SPREAD or x.shares <= 0 or x.wacc <= -1:
        return None
    revenue = x.revenue
    flows: list[float] = []
    pv = 0.0
    for t, g in enumerate(growth_path(x.growth, x.terminal_growth), start=1):
        revenue *= 1 + g
        flow = revenue * x.margin
        flows.append(flow)
        pv += flow / (1 + x.wacc) ** t
    terminal = flows[-1] * (1 + x.terminal_growth) / (x.wacc - x.terminal_growth)
    pv_terminal = terminal / (1 + x.wacc) ** YEARS
    ev = pv + pv_terminal
    equity = ev - x.debt + x.cash
    return DcfResult(
        ev, equity, equity / x.shares, pv_terminal / ev if ev else math.nan, tuple(flows)
    )


def _constant_growth_value(fcff0: float, g: float, rate: float, terminal: float) -> float:
    pv = 0.0
    flow = fcff0
    for t in range(1, YEARS + 1):
        flow *= 1 + g
        pv += flow / (1 + rate) ** t
    return pv + flow * (1 + terminal) / (rate - terminal) / (1 + rate) ** YEARS


def reverse_dcf(ev: float, fcff0: float, rate: float, terminal: float) -> float | None:
    """Constant 10-year FCF growth that makes the DCF equal `ev` (bisection); none when FCF
    or EV isn't positive, or no growth in [-50%, +100%] reaches it."""
    if fcff0 <= 0 or ev <= 0 or rate - terminal < MIN_SPREAD:
        return None
    lo, hi = SOLVE_BOUNDS
    f_lo = _constant_growth_value(fcff0, lo, rate, terminal) - ev
    f_hi = _constant_growth_value(fcff0, hi, rate, terminal) - ev
    if f_lo > 0 or f_hi < 0:
        return None
    while hi - lo > SOLVE_TOLERANCE:
        mid = (lo + hi) / 2
        if _constant_growth_value(fcff0, mid, rate, terminal) - ev > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


@dataclass(frozen=True, slots=True)
class BandPoint:
    mean: float | None
    upper: float | None
    lower: float | None


def bands(days: Sequence[date], values: Sequence[float | None]) -> list[BandPoint]:
    """Rolling `BAND_YEARS` mean +/- 1 sigma of the values up to and including each day."""
    window = timedelta(days=round(BAND_YEARS * 365.25))
    out: list[BandPoint] = []
    lo = 0
    for i, day in enumerate(days):
        while days[lo] < day - window:
            lo += 1
        past = [(d, v) for d, v in zip(days[lo : i + 1], values[lo : i + 1], strict=True)
                if v is not None]  # fmt: skip
        if not past or day - past[0][0] < BAND_MIN:
            out.append(BandPoint(None, None, None))
            continue
        xs = [v for _, v in past]
        mean = sum(xs) / len(xs)
        sd = math.sqrt(sum((v - mean) ** 2 for v in xs) / len(xs))
        out.append(BandPoint(mean, mean + sd, mean - sd))
    return out


def percentile(current: float | None, history: Sequence[float | None]) -> float | None:
    xs = [v for v in history if v is not None]
    if current is None or not xs:
        return None
    return sum(1 for v in xs if v <= current) / len(xs)


def sensitivity(
    x: DcfInputs, waccs: Sequence[float], growths: Sequence[float]
) -> list[list[float | None]]:
    """Per-share value for each WACC (rows) and terminal growth (columns)."""
    out: list[list[float | None]] = []
    for w in waccs:
        row: list[float | None] = []
        for g in growths:
            r = dcf(DcfInputs(x.revenue, x.growth, x.margin, w, g, x.debt, x.cash, x.shares))
            row.append(r.per_share if r else None)
        out.append(row)
    return out
