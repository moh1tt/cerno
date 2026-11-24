# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic synthetic market data for the demo set (no I/O).

Daily prices: a two-factor model (market + sector) driving geometric Brownian motion
with Poisson jumps, so names in a sector co-move and vols look realistic. Each path is
rescaled so its final close sits at a sector-typical P/E on the company's real (SEC)
EPS, which keeps valuations sane. Intraday: a Brownian *bridge* over two sessions that
starts and ends at the last daily close, so the replay loop has no jump when it wraps.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from cerno.plugin_sdk.schemas import FundamentalFact, PeriodType
from cerno.providers.builtin.demo.universe import EPS_CONCEPTS, REVENUE_CONCEPTS, SECTORS

TRADING_DAYS = 252
DT = 1 / TRADING_DAYS
MARKET_VOL = 0.16
MARKET_DRIFT = 0.07
JUMPS_PER_YEAR = 4  # roughly one per earnings season
JUMP_VOL = 0.06
SESSION_MINUTES = 390
LOOP_MINUTES = 2 * SESSION_MINUTES


def rng_for(*parts: object) -> random.Random:
    """A `Random` seeded from the parts (stable across runs, unlike `hash()`)."""
    digest = hashlib.sha256(":".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311  # simulation, not crypto


def weekdays_ending(end: date, n: int) -> list[date]:
    """The `n` weekdays up to and including `end` (exchange holidays are not modelled)."""
    days: list[date] = []
    d = end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return days[::-1]


@dataclass(frozen=True, slots=True)
class PriceSpec:
    symbol: str
    sector: str
    target_close: float
    avg_volume: float
    jumps: bool = True
    """Earnings-style jumps; off for index ETFs, which diversify them away."""


@dataclass(frozen=True, slots=True)
class Ohlcv:
    open: float
    high: float
    low: float
    close: float
    volume: float


def total_vol(sector: str) -> float:
    m = SECTORS[sector]
    return math.sqrt((m.beta * MARKET_VOL) ** 2 + m.sector_vol**2 + m.idio_vol**2)


def _ohlc(o: float, c: float, wick: float, rng: random.Random, volume: float) -> Ohlcv:
    o, c = round(o, 2), round(c, 2)
    hi = round(max(o, c) * math.exp(abs(rng.gauss(0, wick))), 2)
    lo = round(min(o, c) * math.exp(-abs(rng.gauss(0, wick))), 2)
    return Ohlcv(o, max(hi, o, c), min(lo, o, c), c, float(round(volume)))


def simulate_daily(specs: Sequence[PriceSpec], n_days: int, seed: int) -> dict[str, list[Ohlcv]]:
    sqdt = math.sqrt(DT)
    mkt_rng = rng_for(seed, "market")
    market = [mkt_rng.gauss(0, 1) for _ in range(n_days)]
    sector_shocks: dict[str, list[float]] = {}
    for name in sorted({s.sector for s in specs}):
        sector_rng = rng_for(seed, "sector", name)
        sector_shocks[name] = [sector_rng.gauss(0, 1) for _ in range(n_days)]

    out: dict[str, list[Ohlcv]] = {}
    for spec in specs:
        model = SECTORS[spec.sector]
        rng = rng_for(seed, "symbol", spec.symbol)
        vol = total_vol(spec.sector)
        mu = (model.drift - 0.5 * vol**2) * DT
        log_p = 0.0
        closes: list[float] = []
        moves: list[float] = []
        for t in range(n_days):
            r = mu + sqdt * (
                model.beta * MARKET_VOL * market[t]
                + model.sector_vol * sector_shocks[spec.sector][t]
                + model.idio_vol * rng.gauss(0, 1)
            )
            if spec.jumps and rng.random() < JUMPS_PER_YEAR * DT:
                r += rng.gauss(0, JUMP_VOL)
            log_p += r
            closes.append(math.exp(log_p))
            moves.append(abs(r))
        scale = spec.target_close / closes[-1]
        daily_vol = vol * sqdt
        bars: list[Ohlcv] = []
        prev = closes[0] * scale
        for t, raw in enumerate(closes):
            close = raw * scale
            open_ = prev * math.exp(rng.gauss(0, 0.25 * daily_vol))
            surprise = moves[t] / daily_vol
            volume = spec.avg_volume * math.exp(rng.gauss(0, 0.3)) * (0.8 + 0.2 * surprise)
            bars.append(_ohlc(open_, close, 0.4 * daily_vol, rng, volume))
            prev = close
        # The last close must be exact: replay starts from it.
        last = bars[-1]
        bars[-1] = Ohlcv(
            last.open, max(last.high, spec.target_close), min(last.low, spec.target_close),
            round(spec.target_close, 2), last.volume,
        )  # fmt: skip
        out[spec.symbol] = bars
    return out


def intraday_loop(symbol: str, sector: str, p0: float, avg_volume: float, seed: int) -> list[Ohlcv]:
    """`LOOP_MINUTES` one-minute bars: two sessions that start and end at `p0`."""
    rng = rng_for(seed, "intraday", symbol)
    sigma = total_vol(sector) * math.sqrt(DT / SESSION_MINUTES) * 1.15
    walk = [0.0]
    for _ in range(LOOP_MINUTES):
        walk.append(walk[-1] + rng.gauss(0, sigma))
    end = walk[-1]
    prices = [p0 * math.exp(w - end * k / LOOP_MINUTES) for k, w in enumerate(walk)]
    weights = [_u_shape(k % SESSION_MINUTES) for k in range(LOOP_MINUTES)]
    per_weight = 2 * avg_volume / sum(weights)
    return [
        _ohlc(
            prices[k],
            prices[k + 1],
            0.5 * sigma,
            rng,
            per_weight * weights[k] * rng.uniform(0.6, 1.4),
        )
        for k in range(LOOP_MINUTES)
    ]


def _u_shape(minute: int) -> float:
    """Intraday volume profile: heavy at the open and the close."""
    return 1 + 2.5 * math.exp(-minute / 25) + 1.5 * math.exp(-(SESSION_MINUTES - 1 - minute) / 25)


# --- fundamentals-derived synthetic data -----------------------------------------------


def first_concept(
    facts: Iterable[FundamentalFact], concepts: Sequence[str]
) -> list[FundamentalFact]:
    """Facts of the most current concept among `concepts` (companies switch tags over
    time, e.g. `SalesRevenueNet` → `RevenueFromContract…`); ties go to the earlier one."""
    by_concept: dict[str, list[FundamentalFact]] = {}
    for f in facts:
        if f.concept in concepts and f.period_type is not PeriodType.INSTANT:
            by_concept.setdefault(f.concept, []).append(f)
    if not by_concept:
        return []
    best = max(
        by_concept,
        key=lambda c: (
            any(f.period_type is PeriodType.ANNUAL for f in by_concept[c]),
            max(f.period_end for f in by_concept[c]),
            -concepts.index(c),
        ),
    )
    return by_concept[best]


def as_first_reported(
    facts: Iterable[FundamentalFact], period: PeriodType
) -> list[FundamentalFact]:
    """One fact per period end — the original filing's value — oldest first."""
    first: dict[date, FundamentalFact] = {}
    for f in facts:
        if f.period_type is period and (
            f.period_end not in first or f.filed_at < first[f.period_end].filed_at
        ):
            first[f.period_end] = f
    return [first[k] for k in sorted(first)]


def latest_annual_eps(facts: Sequence[FundamentalFact]) -> float | None:
    annual = [f for f in as_first_reported(first_concept(facts, EPS_CONCEPTS), PeriodType.ANNUAL)
              if f.unit == "USD/shares"]  # fmt: skip
    return annual[-1].value if annual else None


def target_close(symbol: str, sector: str, facts: Sequence[FundamentalFact], seed: int) -> float:
    rng = rng_for(seed, "target", symbol)
    eps = latest_annual_eps(facts)
    if eps is not None and eps > 0:
        return round(SECTORS[sector].pe * eps * rng.uniform(0.8, 1.25), 2)
    return round(rng.uniform(40, 250), 2)  # loss-making or non-USD filer


@dataclass(frozen=True, slots=True)
class Surprise:
    fiscal_period_end: date
    reported_at: datetime
    eps_actual: float | None
    eps_estimate: float | None
    revenue_actual: float | None
    revenue_estimate: float | None


@dataclass(frozen=True, slots=True)
class Estimate:
    fiscal_period_end: date
    period_type: PeriodType
    metric: str
    mean: float
    high: float
    low: float
    analysts: int


def surprises(
    symbol: str, facts: Sequence[FundamentalFact], seed: int, n: int = 8
) -> list[Surprise]:
    rng = rng_for(seed, "surprise", symbol)
    eps = {
        f.period_end: f
        for f in as_first_reported(first_concept(facts, EPS_CONCEPTS), PeriodType.QUARTERLY)
    }
    rev = {
        f.period_end: f
        for f in as_first_reported(first_concept(facts, REVENUE_CONCEPTS), PeriodType.QUARTERLY)
    }
    out: list[Surprise] = []
    for end in sorted(eps)[-n:]:
        actual = eps[end].value
        est = round(actual - abs(actual) * rng.gauss(0.03, 0.05), 2)
        r = rev.get(end)
        r_est = round(r.value * (1 - rng.gauss(0.01, 0.015)), -3) if r else None
        out.append(Surprise(end, eps[end].filed_at, actual, est, r.value if r else None, r_est))
    return out


def _month_end(d: date) -> date:
    nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


def consensus(
    symbol: str, sector: str, facts: Sequence[FundamentalFact], seed: int
) -> list[Estimate]:
    """Next 4 quarters and next 2 fiscal years of EPS and revenue."""
    rng = rng_for(seed, "consensus", symbol)
    growth = SECTORS[sector].eps_growth + rng.gauss(0, 0.03)
    analysts = rng.randint(12, 45)
    out: list[Estimate] = []
    for metric, concepts in (("eps", EPS_CONCEPTS), ("revenue", REVENUE_CONCEPTS)):
        series = first_concept(facts, concepts)
        quarters = as_first_reported(series, PeriodType.QUARTERLY)
        years = as_first_reported(series, PeriodType.ANNUAL)
        if not years:
            continue
        fy = years[-1]
        last_q_end = max(fy.period_end, quarters[-1].period_end if quarters else fy.period_end)
        base_q = (
            sum(q.value for q in quarters[-4:]) / len(quarters[-4:]) if quarters else fy.value / 4
        )
        plan = [(PeriodType.QUARTERLY, k, base_q) for k in range(1, 5)]
        plan += [(PeriodType.ANNUAL, k, fy.value) for k in (1, 2)]
        for kind, k, base in plan:
            if kind is PeriodType.QUARTERLY:
                end, years_out = _month_end(last_q_end + timedelta(days=91 * k - 15)), k / 4
            else:
                end, years_out = _month_end(fy.period_end + timedelta(days=365 * k - 15)), float(k)
            mean = base * (1 + growth) ** years_out
            spread = abs(mean) * rng.uniform(0.04, 0.12) * (1 + years_out / 2)
            digits = 2 if metric == "eps" else -6
            count = max(3, analysts - rng.randint(0, 6))
            out.append(
                Estimate(
                    end, kind, metric, round(mean, digits),
                    round(mean + spread, digits), round(mean - spread, digits), count,
                )
            )  # fmt: skip
    return out
