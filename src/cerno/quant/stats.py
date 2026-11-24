# SPDX-License-Identifier: AGPL-3.0-or-later
"""Key stats for the ticker page (EQ-4; methodology §1.2). Pure functions on prices and
reported values; loading lives in `cerno.securities.stats`."""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from cerno.quant.registry import Metric, Unit, register

YEAR = timedelta(days=365)
ADV_SESSIONS = 63
ADV_MIN = 20
BETA_WEEKS = 104
BETA_MIN_WEEKS = 52
VASICEK = (0.67, 0.33)
TTM_SPAN = (timedelta(days=350), timedelta(days=380))
"""Four quarters must cover about a year (fiscal quarters run 12-14 weeks)."""
QUARTER_GAP = timedelta(days=7)
"""Allowed slack between one quarter's end and the next one's start."""

MARKET_CAP = register(Metric(
    "market_cap", 1, "Market cap", Unit.USD,
    "Last close × cover-page shares outstanding (all classes)",
    "Value of all shares at the last close, using the latest share count a filing reported.",
    "cerno.bars.store.read_daily",
))  # fmt: skip
SHARES = register(Metric(
    "shares_outstanding", 1, "Shares outstanding", Unit.SHARES,
    "Cover-page shares outstanding from the latest filing (all classes)",
    "Shares the company reported on the cover of its latest 10-K or 10-Q.",
    "cerno.fundamentals.store.shares_history",
))  # fmt: skip
HIGH_52W = register(Metric(
    "high_52w", 1, "52-week high", Unit.PRICE,
    "max(split-adjusted daily high) over the 365 days to the last close",
    "Highest traded price in the past year, adjusted for splits.",
    "cerno.quant.stats.range_52w",
))  # fmt: skip
LOW_52W = register(Metric(
    "low_52w", 1, "52-week low", Unit.PRICE,
    "min(split-adjusted daily low) over the 365 days to the last close",
    "Lowest traded price in the past year, adjusted for splits.",
    "cerno.quant.stats.range_52w",
))  # fmt: skip
ADV = register(Metric(
    "adv_3m", 1, "Avg volume (3M)", Unit.SHARES,
    f"mean(split-adjusted daily volume) over the last {ADV_SESSIONS} sessions "
    f"(at least {ADV_MIN})",
    "Typical number of shares traded per day over about three months.",
    "cerno.quant.stats.adv",
))  # fmt: skip
PE_TTM = register(Metric(
    "pe_ttm", 1, "P/E (TTM)", Unit.RATIO,
    "Last close / trailing-twelve-month diluted EPS (methodology §1.2: latest fiscal "
    "year, four quarters, or year rolled forward by quarters); none when EPS ≤ 0",
    "Price paid per dollar of the last twelve months of earnings.",
    "cerno.quant.stats.pe_ttm",
))  # fmt: skip
PS_TTM = register(Metric(
    "ps_ttm", 1, "P/S (TTM)", Unit.RATIO,
    "Market cap / trailing-twelve-month revenue (methodology §1.2)",
    "Market value per dollar of the last twelve months of sales.",
    "cerno.quant.stats.ps_ttm",
))  # fmt: skip
DIV_YIELD = register(Metric(
    "dividend_yield_ttm", 1, "Dividend yield (TTM)", Unit.FRACTION,
    "Split-adjusted cash dividends with ex-dates in the last 365 days / last close",
    "Dividends paid over the past year as a share of the price.",
    "cerno.quant.stats.dividend_yield",
))  # fmt: skip
BETA = register(Metric(
    "beta_2y", 1, "Beta (2Y weekly)", Unit.NUMBER,
    f"{VASICEK[0]}·β + {VASICEK[1]}, β = OLS slope of weekly total returns on SPY's over "
    f"the last {BETA_WEEKS} weeks (at least {BETA_MIN_WEEKS})",
    "How much the stock has moved with the market (1 = in step), shrunk toward 1 to damp "
    "noise (Vasicek).",
    "cerno.quant.stats.beta",
))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Quarter:
    start: date | None
    end: date
    value: float


def ttm(quarters: Sequence[Quarter]) -> float | None:
    """Sum of the latest four quarters if they are contiguous and span about a year."""
    latest = sorted(quarters, key=lambda q: q.end)[-4:]
    if len(latest) < 4:
        return None
    for prev, cur in itertools.pairwise(latest):
        if cur.start is not None and abs(cur.start - (prev.end + timedelta(days=1))) > QUARTER_GAP:
            return None
    first_start = latest[0].start or (latest[0].end - timedelta(days=91))
    if not TTM_SPAN[0] <= latest[-1].end - first_start <= TTM_SPAN[1]:
        return None
    return sum(q.value for q in latest)


def trailing(quarters: Sequence[Quarter], annual: Sequence[Quarter]) -> float | None:
    """Trailing-twelve-month value, in order of preference:

    1. the latest fiscal year, when it is at least as recent as the newest quarter;
    2. the four latest quarters, when contiguous;
    3. the latest fiscal year + this fiscal year's quarters - the same quarters a year
       earlier. Fiscal Q4 is usually filed only inside the 10-K's annual figure, so (2)
       fails for three quarters of every year. Per-share values roll forward the same way
       (the usual vendor convention; share-count drift makes it approximate).
    """
    newest_q = max((x.end for x in quarters), default=None)
    year = max(annual, key=lambda x: x.end, default=None)
    if year is not None and (newest_q is None or year.end >= newest_q):
        return year.value
    four = ttm(quarters)
    if four is not None or year is None:
        return four
    current = [x for x in quarters if x.end > year.end]
    total = year.value
    for x in current:
        prior = [
            p for p in quarters if TTM_SPAN[0] <= x.end - p.end <= TTM_SPAN[1] and p.end <= year.end
        ]
        if len(prior) != 1:
            return None
        total += x.value - prior[0].value
    return total


def range_52w(
    days: Sequence[date], highs: Sequence[float], lows: Sequence[float]
) -> tuple[float, float] | None:
    """(low, high) over the 365 days to the last bar."""
    if not days:
        return None
    since = days[-1] - YEAR
    kept = [i for i, d in enumerate(days) if d > since]
    return min(lows[i] for i in kept), max(highs[i] for i in kept)


def adv(volumes: Sequence[float]) -> float | None:
    recent = volumes[-ADV_SESSIONS:]
    return sum(recent) / len(recent) if len(recent) >= ADV_MIN else None


def pe_ttm(price: float | None, eps_ttm: float | None) -> float | None:
    if price is None or eps_ttm is None or eps_ttm <= 0:
        return None
    return price / eps_ttm


def ps_ttm(market_cap: float | None, revenue_ttm: float | None) -> float | None:
    if market_cap is None or revenue_ttm is None or revenue_ttm <= 0:
        return None
    return market_cap / revenue_ttm


@dataclass(frozen=True, slots=True)
class Dividend:
    ex_date: date
    amount: float
    """Cash per share as paid."""


def dividend_yield(
    price: float | None,
    dividends: Sequence[Dividend],
    splits: Sequence[tuple[date, float]],
    as_of: date,
) -> float | None:
    """Trailing-year dividends, each restated to today's share count, over the price."""
    if price is None or price <= 0:
        return None
    total = 0.0
    for d in dividends:
        if as_of - YEAR < d.ex_date <= as_of:
            factor = 1.0
            for ex, ratio in splits:
                if d.ex_date < ex <= as_of and ratio > 0:
                    factor /= ratio
            total += d.amount * factor
    return total / price


def weekly_returns(days: Sequence[date], closes: Sequence[float]) -> dict[date, float]:
    """Return per week (keyed by its Monday) from each week's last close."""
    last: dict[date, float] = {}
    for d, c in zip(days, closes, strict=True):
        last[d - timedelta(days=d.weekday())] = c
    weeks = sorted(last)
    return {w: last[w] / last[p] - 1 for p, w in itertools.pairwise(weeks)}


def beta(stock: dict[date, float], market: dict[date, float]) -> float | None:
    """Vasicek-shrunk OLS beta over the latest `BETA_WEEKS` weeks both have."""
    common = sorted(set(stock) & set(market))[-BETA_WEEKS:]
    if len(common) < BETA_MIN_WEEKS:
        return None
    xs = [market[w] for w in common]
    ys = [stock[w] for w in common]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    var = sum((x - mx) ** 2 for x in xs)
    if var == 0:
        return None
    raw = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / var
    return VASICEK[0] * raw + VASICEK[1]
