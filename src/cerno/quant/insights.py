# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cerno Snapshot (EQ-2): deterministic insight templates. Each template turns a few numbers
into one sentence with a salience score in [0, 1] and a link to the evidence; the Snapshot
shows the three most salient, at most two from one category. Pure functions; loading lives
in `cerno.securities.snapshot`."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from cerno.quant import technicals as ta
from cerno.quant.registry import Metric, Unit, register

SHOWN = 3
PER_CATEGORY = 2
CROSS_WINDOW = 20
"""A 50/200-day cross counts as news for this many sessions."""
NEAR_HIGH, NEAR_LOW, DEEP_DRAWDOWN = 0.03, 0.05, 0.20
REL_VOLUME_MIN = 2.0
RSI_HIGH, RSI_LOW = 70.0, 30.0
MIN_GAP = 0.005

RETURN_1Y = register(Metric(
    "return_1y", 1, "1-year total return", Unit.FRACTION,
    "Total-return-adjusted close today / the close 365 days earlier (or the session before) - 1",
    "Price change over a year with dividends reinvested.",
    "cerno.quant.insights.relative_return",
))  # fmt: skip
REL_VOLUME = register(Metric(
    "relative_volume", 1, "Relative volume", Unit.RATIO,
    "Last session's volume / mean volume of the 63 sessions before it",
    "How busy the last session was compared with a typical day.",
    "cerno.quant.insights.volume_spike",
))  # fmt: skip
REVENUE_GROWTH = register(Metric(
    "revenue_growth_yoy", 1, "Revenue growth (YoY)", Unit.FRACTION,
    "Latest quarter's revenue / revenue of the quarter ending 350-380 days earlier - 1",
    "Sales growth against the same quarter a year before.",
    "cerno.quant.insights.revenue_growth",
))  # fmt: skip
GROSS_MARGIN_CHANGE = register(Metric(
    "gross_margin_change_yoy", 1, "Gross margin change (YoY)", Unit.FRACTION,
    "Gross profit / revenue of the latest quarter minus the same of the quarter ending "
    "350-380 days earlier",
    "How much more (or less) of each sales dollar is left after the cost of sales than a "
    "year before.",
    "cerno.quant.insights.margin_change",
))  # fmt: skip


class Category(StrEnum):
    TREND = "trend"
    PERFORMANCE = "performance"
    ACTIVITY = "activity"
    FUNDAMENTALS = "fundamentals"


class Tone(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


@dataclass(frozen=True, slots=True)
class Evidence:
    """Where the numbers can be checked: a ticker-page tab, set up to show them."""

    tab: str
    indicators: tuple[str, ...] = ()
    compare: tuple[str, ...] = ()
    range: str | None = None
    metric: str | None = None
    """A metric registry id the claim rests on."""


@dataclass(frozen=True, slots=True)
class Insight:
    id: str
    category: Category
    tone: Tone
    text: str
    score: float
    evidence: Evidence
    values: dict[str, float] = field(default_factory=dict)
    """The numbers the sentence quotes, unrounded."""


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


def _day(d: date) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _pct(x: float, digits: int = 1) -> str:
    return f"{abs(x) * 100:.{digits}f}%"


def _sessions(n: int) -> str:
    return "1 session" if n == 1 else f"{n} sessions"


def trend(closes: Sequence[float]) -> Insight | None:
    """A recent 50/200-day cross, else how long the close has held on one side of its
    200-day average."""
    if len(closes) < 200:
        return None
    fast, slow = ta.sma(closes, 50), ta.sma(closes, 200)
    chart = Evidence("chart", ("sma:50", "sma:200"), range="1Y", metric="sma")
    for back in range(min(CROSS_WINDOW, len(closes) - 200)):
        i = len(closes) - 1 - back
        f0, s0, f1, s1 = fast[i - 1], slow[i - 1], fast[i], slow[i]
        if None in (f0, s0, f1, s1):
            break
        assert f0 is not None and s0 is not None and f1 is not None and s1 is not None
        if (f0 <= s0) != (f1 <= s1):
            up = f1 > s1
            when = "on the last session" if back == 0 else f"{_sessions(back)} ago"
            return Insight(
                "sma_cross", Category.TREND, Tone.POSITIVE if up else Tone.NEGATIVE,
                f"50-day average crossed {'above' if up else 'below'} the 200-day {when}",
                0.9 - 0.02 * back, chart, {"sessions_ago": float(back)},
            )  # fmt: skip
    last = slow[-1]
    assert last is not None
    above = closes[-1] > last
    streak = 0
    for c, s in zip(reversed(closes), reversed(slow), strict=False):
        if s is None or (c > s) != above:
            break
        streak += 1
    gap = closes[-1] / last - 1
    if abs(gap) < MIN_GAP:
        return None  # hugging the average says nothing
    return Insight(
        "sma200_streak", Category.TREND, Tone.POSITIVE if above else Tone.NEGATIVE,
        f"{_pct(gap)} {'above' if above else 'below'} its 200-day average, "
        f"{'above' if above else 'below'} it for {_sessions(streak)} straight",
        _clip(streak / 150) * 0.5 + _clip(abs(gap) / 0.25) * 0.3, chart,
        {"gap": gap, "streak": float(streak)},
    )  # fmt: skip


def range_position(price: float, low: float, high: float) -> Insight | None:
    if high <= 0 or low <= 0 or high < low:
        return None
    evidence = Evidence("overview", metric="high_52w")
    off_high = 1 - price / high
    off_low = price / low - 1
    if off_high <= NEAR_HIGH:
        text = (
            "At its 52-week high"
            if off_high <= 0.001
            else f"Within {_pct(off_high)} of its 52-week high (${high:,.2f})"
        )
        return Insight(
            "near_high", Category.TREND, Tone.POSITIVE, text, 0.75 + (NEAR_HIGH - off_high) * 5,
            evidence, {"off_high": off_high},
        )  # fmt: skip
    if off_low <= NEAR_LOW:
        return Insight(
            "near_low", Category.TREND, Tone.NEGATIVE,
            f"Within {_pct(off_low)} of its 52-week low (${low:,.2f})",
            0.75 + (NEAR_LOW - off_low) * 3, Evidence("overview", metric="low_52w"),
            {"off_low": off_low},
        )  # fmt: skip
    if off_high >= DEEP_DRAWDOWN:
        return Insight(
            "drawdown", Category.TREND, Tone.NEGATIVE,
            f"{_pct(off_high, 0)} below its 52-week high (${high:,.2f})",
            _clip(off_high / 0.5) * 0.8, evidence, {"off_high": off_high},
        )  # fmt: skip
    return None


def relative_return(stock: float, benchmark: float, benchmark_symbol: str) -> Insight:
    diff = stock - benchmark
    verb = "Up" if stock >= 0 else "Down"
    side = "ahead of" if diff >= 0 else "behind"
    return Insight(
        "vs_benchmark", Category.PERFORMANCE, Tone.POSITIVE if diff >= 0 else Tone.NEGATIVE,
        f"{verb} {_pct(stock)} over 12 months with dividends, {abs(diff) * 100:.1f} points "
        f"{side} {benchmark_symbol}",
        _clip(abs(diff) / 0.3) * 0.85,
        Evidence("chart", compare=(benchmark_symbol,), range="1Y", metric=RETURN_1Y.id),
        {"return": stock, "benchmark_return": benchmark},
    )  # fmt: skip


def momentum(closes: Sequence[float]) -> Insight | None:
    line = ta.rsi(closes, 14)
    value = line[-1] if line else None
    if value is None or RSI_LOW < value < RSI_HIGH:
        return None
    high = value >= RSI_HIGH
    excess = value - RSI_HIGH if high else RSI_LOW - value
    return Insight(
        "rsi_extreme", Category.TREND, Tone.NEUTRAL,
        f"RSI(14) at {value:.0f}, {'above the 70 overbought' if high else 'below the 30 oversold'} "
        "line",
        0.45 + _clip(excess / 20) * 0.4, Evidence("chart", ("rsi:14",), range="6M", metric="rsi"),
        {"rsi": value},
    )  # fmt: skip


def volume_spike(day: date, volumes: Sequence[float]) -> Insight | None:
    if len(volumes) < 21:
        return None
    base = volumes[-64:-1]
    avg = sum(base) / len(base)
    if avg <= 0:
        return None
    rel = volumes[-1] / avg
    if rel < REL_VOLUME_MIN:
        return None
    return Insight(
        "volume_spike", Category.ACTIVITY, Tone.NEUTRAL,
        f"Traded {rel:.1f}× its 3-month average volume on {_day(day)}",
        0.4 + _clip((rel - 1) / 5) * 0.5, Evidence("chart", range="6M", metric=REL_VOLUME.id),
        {"relative_volume": rel},
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class QuarterValues:
    end: date
    revenue: float | None
    gross_profit: float | None


def _year_ago(quarters: Sequence[QuarterValues]) -> tuple[QuarterValues, QuarterValues] | None:
    if not quarters:
        return None
    latest = max(quarters, key=lambda q: q.end)
    prior = [q for q in quarters if 350 <= (latest.end - q.end).days <= 380]
    return (latest, prior[0]) if len(prior) == 1 else None


def revenue_growth(quarters: Sequence[QuarterValues]) -> Insight | None:
    pair = _year_ago(quarters)
    if pair is None:
        return None
    now, then = pair
    if now.revenue is None or then.revenue is None or then.revenue <= 0:
        return None
    g = now.revenue / then.revenue - 1
    return Insight(
        "revenue_growth", Category.FUNDAMENTALS, Tone.POSITIVE if g >= 0 else Tone.NEGATIVE,
        f"Revenue {'grew' if g >= 0 else 'fell'} {_pct(g)} year over year in the quarter "
        f"ended {_day(now.end)}",
        _clip(abs(g) / 0.3) * 0.9, Evidence("financials", metric=REVENUE_GROWTH.id),
        {"growth": g},
    )  # fmt: skip


def margin_change(quarters: Sequence[QuarterValues]) -> Insight | None:
    pair = _year_ago(quarters)
    if pair is None:
        return None
    now, then = pair
    if None in (now.revenue, now.gross_profit, then.revenue, then.gross_profit):
        return None
    assert now.revenue and now.gross_profit is not None
    assert then.revenue and then.gross_profit is not None
    if now.revenue <= 0 or then.revenue <= 0:
        return None
    m1, m0 = now.gross_profit / now.revenue, then.gross_profit / then.revenue
    bps = (m1 - m0) * 10_000
    if abs(bps) < 25:
        return None
    return Insight(
        "gross_margin", Category.FUNDAMENTALS, Tone.POSITIVE if bps > 0 else Tone.NEGATIVE,
        f"Gross margin {'expanded' if bps > 0 else 'contracted'} {abs(bps):.0f} bps year over "
        f"year to {m1 * 100:.1f}% (quarter ended {_day(now.end)})",
        _clip(abs(bps) / 500) * 0.9, Evidence("financials", metric=GROSS_MARGIN_CHANGE.id),
        {"margin": m1, "prior_margin": m0, "change_bps": bps},
    )  # fmt: skip


def pick(candidates: Sequence[Insight | None]) -> list[Insight]:
    """The `SHOWN` most salient, at most `PER_CATEGORY` per category; ties keep input order."""
    ranked = sorted((c for c in candidates if c is not None), key=lambda c: -c.score)
    out: list[Insight] = []
    per: dict[Category, int] = {}
    for c in ranked:
        if per.get(c.category, 0) >= PER_CATEGORY:
            continue
        out.append(c)
        per[c.category] = per.get(c.category, 0) + 1
        if len(out) == SHOWN:
            break
    return out
