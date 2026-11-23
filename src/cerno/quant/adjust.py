# SPDX-License-Identifier: AGPL-3.0-or-later
"""Price adjustment factors for splits and dividends (MD-32; 05-quant-methodology §1.1).

Bars are stored raw. A bar on day `d` is adjusted by every corporate action whose ex-date
is after `d`:

- split `r` new shares per old share:   price * 1/r,  volume * r
- dividend `D` (cash as paid), with `C` the raw close of the last session before the
  ex-date:                              price * (1 - D / C)      (total return only)

Factors multiply. Because `D` and `C` are both as of that day, no split correction is
needed. The result is a list of breakpoints: bars before `before` (and on or after the
previous breakpoint) take that breakpoint's factors; bars after the last one take 1.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from cerno.plugin_sdk.schemas import Adjustment


@dataclass(frozen=True, slots=True)
class SplitEvent:
    ex_date: date
    ratio: float
    """New shares per old share: 4-for-1 is 4, 1-for-10 reverse split is 0.1."""


@dataclass(frozen=True, slots=True)
class DividendEvent:
    ex_date: date
    amount: float


@dataclass(frozen=True, slots=True)
class Breakpoint:
    before: date
    price: float
    volume: float


def breakpoints(
    adjust: Adjustment,
    splits: Iterable[SplitEvent],
    dividends: Iterable[DividendEvent] = (),
    prev_close: Mapping[date, float] | None = None,
) -> list[Breakpoint]:
    """Cumulative factors, oldest ex-date first.

    `prev_close[ex_date]` is the raw close of the session before a dividend's ex-date;
    dividends without one (no stored bar before it) or that would make the factor ≤ 0 are
    skipped, as the bars they'd adjust aren't meaningful."""
    if adjust is Adjustment.RAW:
        return []
    per_day: dict[date, tuple[float, float]] = {}
    for s in splits:
        if s.ratio > 0 and s.ratio != 1:
            price, volume = per_day.get(s.ex_date, (1.0, 1.0))
            per_day[s.ex_date] = (price / s.ratio, volume * s.ratio)
    if adjust is Adjustment.TOTAL:
        closes = prev_close or {}
        for d in dividends:
            close = closes.get(d.ex_date)
            if d.amount <= 0 or not close or close <= 0 or d.amount >= close:
                continue
            price, volume = per_day.get(d.ex_date, (1.0, 1.0))
            per_day[d.ex_date] = (price * (1 - d.amount / close), volume)
    out: list[Breakpoint] = []
    price = volume = 1.0
    for day in sorted(per_day, reverse=True):  # newest first: factors accumulate backwards
        p, v = per_day[day]
        price, volume = price * p, volume * v
        out.append(Breakpoint(day, price, volume))
    return out[::-1]


def factor_on(points: list[Breakpoint], day: date) -> tuple[float, float]:
    """(price, volume) factor for a bar on `day`; reference implementation for tests."""
    for p in points:  # oldest first: the first ex-date after `day` holds the cumulative factor
        if day < p.before:
            return p.price, p.volume
    return 1.0, 1.0
