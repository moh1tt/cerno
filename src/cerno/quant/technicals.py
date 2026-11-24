# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chart indicators (EQ-11; methodology §5): pure functions on oldest-first bar arrays.

Every line has one value per input bar, None where the indicator isn't defined yet
(warm-up). Wilder smoothing (RSI, ATR) seeds with the simple mean of the first `n` values;
EMAs seed with the SMA of their first `n` values (the usual charting convention).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from cerno.quant.registry import Metric, Unit, register

Line = list[float | None]

SMA = register(Metric(
    "sma", 1, "Simple moving average", Unit.PRICE,
    "SMA(n)_t = mean(close_{t-n+1..t})",
    "Average close over the last n bars.",
    "cerno.quant.technicals.sma",
))  # fmt: skip
EMA = register(Metric(
    "ema", 1, "Exponential moving average", Unit.PRICE,
    "EMA(n)_t = a·close_t + (1-a)·EMA_{t-1}, a = 2/(n+1); seeded with SMA(n)",
    "Average close that weights recent bars more.",
    "cerno.quant.technicals.ema",
))  # fmt: skip
BOLLINGER = register(Metric(
    "bollinger", 1, "Bollinger bands", Unit.PRICE,
    "middle = SMA(n); upper/lower = middle ± k·sd, sd = population std dev of the "
    "last n closes (n = 20, k = 2)",
    "A band around the average that widens when prices swing more.",
    "cerno.quant.technicals.bollinger",
))  # fmt: skip
VWAP = register(Metric(
    "vwap", 1, "VWAP", Unit.PRICE,
    "Σ(typical·volume) / Σ volume, typical = (high+low+close)/3; intraday resets each "
    "New York session, daily and longer bars anchor at the chart's first bar",
    "Average price weighted by volume traded at it.",
    "cerno.quant.technicals.vwap",
))  # fmt: skip
RSI = register(Metric(
    "rsi", 1, "RSI", Unit.NUMBER,
    "100 - 100/(1+RS), RS = Wilder avg gain / Wilder avg loss over n closes (n = 14); "
    "50 when both are zero",
    "Momentum from 0 to 100; above 70 is often read as overbought, below 30 as oversold.",
    "cerno.quant.technicals.rsi",
))  # fmt: skip
MACD = register(Metric(
    "macd", 1, "MACD", Unit.NUMBER,
    "MACD = EMA(12) - EMA(26); signal = EMA(9) of MACD; histogram = MACD - signal",
    "Gap between a fast and a slow average; crossing its signal line marks a turn.",
    "cerno.quant.technicals.macd",
))  # fmt: skip
ATR = register(Metric(
    "atr", 1, "ATR", Unit.PRICE,
    "Wilder average of true range over n bars (n = 14); TR = max(high-low, |high-prev "
    "close|, |low-prev close|)",
    "Typical size of a bar's move, gaps included.",
    "cerno.quant.technicals.atr",
))  # fmt: skip
OBV = register(Metric(
    "obv", 1, "On-balance volume", Unit.SHARES,
    "OBV_t = OBV_{t-1} + sign(close_t - close_{t-1})·volume_t, from 0 at the chart's first bar",
    "Running total of volume on up bars minus down bars; its level is arbitrary, its trend "
    "matters.",
    "cerno.quant.technicals.obv",
))  # fmt: skip
VOLUME_PROFILE = register(Metric(
    "volume_profile", 1, "Volume profile", Unit.SHARES,
    "Volume by price over the visible bars: the low-high span split into n equal bins "
    "(n = 24); each bar's volume spread over the bins its low-high range overlaps, in "
    "proportion to the overlap",
    "Where in price the most shares traded; the largest bin is the point of control.",
    "cerno.quant.technicals.volume_profile",
))  # fmt: skip
HEIKIN_ASHI = register(Metric(
    "heikin_ashi", 1, "Heikin-Ashi", Unit.PRICE,
    "close = (o+h+l+c)/4; open = (prev HA open + prev HA close)/2, first = (o+c)/2; "
    "high = max(h, HA open, HA close); low = min(l, HA open, HA close)",
    "Smoothed candles that make trends easier to see; not traded prices.",
    "cerno.quant.technicals.heikin_ashi",
))  # fmt: skip


def sma(values: Sequence[float], n: int) -> Line:
    out: Line = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def _ema_from(values: Sequence[float | None], n: int) -> Line:
    """EMA over the defined tail of `values` (leading Nones are skipped)."""
    out: Line = [None] * len(values)
    start = next((i for i, v in enumerate(values) if v is not None), len(values))
    if len(values) - start < n:
        return out
    alpha = 2 / (n + 1)
    seed = [v for v in values[start : start + n] if v is not None]
    prev = sum(seed) / n
    out[start + n - 1] = prev
    for i in range(start + n, len(values)):
        v = values[i]
        assert v is not None  # defined once started
        prev = alpha * v + (1 - alpha) * prev
        out[i] = prev
    return out


def ema(values: Sequence[float], n: int) -> Line:
    return _ema_from(list(values), n)


@dataclass(frozen=True, slots=True)
class Bands:
    upper: Line
    middle: Line
    lower: Line


def bollinger(closes: Sequence[float], n: int = 20, k: float = 2.0) -> Bands:
    middle = sma(closes, n)
    upper: Line = [None] * len(closes)
    lower: Line = [None] * len(closes)
    for i, m in enumerate(middle):
        if m is None:
            continue
        window = closes[i - n + 1 : i + 1]
        sd = math.sqrt(sum((c - m) ** 2 for c in window) / n)
        upper[i], lower[i] = m + k * sd, m - k * sd
    return Bands(upper, middle, lower)


def _wilder(values: Sequence[float], n: int, first: int) -> Line:
    """Wilder smoothing of values[first:], seeded with their first `n` mean."""
    out: Line = [None] * len(values)
    if len(values) - first < n:
        return out
    prev = sum(values[first : first + n]) / n
    out[first + n - 1] = prev
    for i in range(first + n, len(values)):
        prev = (prev * (n - 1) + values[i]) / n
        out[i] = prev
    return out


def rsi(closes: Sequence[float], n: int = 14) -> Line:
    gains = [0.0] + [max(b - a, 0.0) for a, b in itertools.pairwise(closes)]
    losses = [0.0] + [max(a - b, 0.0) for a, b in itertools.pairwise(closes)]
    up, down = _wilder(gains, n, 1), _wilder(losses, n, 1)
    out: Line = [None] * len(closes)
    for i, (g, lo) in enumerate(zip(up, down, strict=True)):
        if g is None or lo is None:
            continue
        if lo == 0:
            out[i] = 50.0 if g == 0 else 100.0  # flat: no direction
        else:
            out[i] = 100 - 100 / (1 + g / lo)
    return out


@dataclass(frozen=True, slots=True)
class Macd:
    macd: Line
    signal: Line
    histogram: Line


def macd(closes: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9) -> Macd:
    f, s = ema(closes, fast), ema(closes, slow)
    line: Line = [
        a - b if a is not None and b is not None else None for a, b in zip(f, s, strict=True)
    ]
    sig = _ema_from(line, signal)
    hist: Line = [
        a - b if a is not None and b is not None else None for a, b in zip(line, sig, strict=True)
    ]
    return Macd(line, sig, hist)


def true_range(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float]
) -> list[float]:
    out: list[float] = []
    for i, (h, lo) in enumerate(zip(highs, lows, strict=True)):
        if i == 0:
            out.append(h - lo)
        else:
            pc = closes[i - 1]
            out.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    return out


def atr(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], n: int = 14
) -> Line:
    # The first bar has no previous close: its TR is only high - low, so start after it.
    return _wilder(true_range(highs, lows, closes), n, 1)


def obv(closes: Sequence[float], volumes: Sequence[float]) -> Line:
    out: Line = []
    total = 0.0
    for i, (c, v) in enumerate(zip(closes, volumes, strict=True)):
        if i > 0:
            prev = closes[i - 1]
            total += v if c > prev else -v if c < prev else 0.0
        out.append(total)
    return out


def vwap(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    volumes: Sequence[float],
    sessions: Sequence[date] | None = None,
) -> Line:
    """Cumulative VWAP, restarting whenever `sessions` changes (None: one anchor)."""
    out: Line = []
    pv = vol = 0.0
    for i, (h, lo, c, v) in enumerate(zip(highs, lows, closes, volumes, strict=True)):
        if sessions is not None and i > 0 and sessions[i] != sessions[i - 1]:
            pv = vol = 0.0
        pv += (h + lo + c) / 3 * v
        vol += v
        out.append(pv / vol if vol > 0 else None)
    return out


@dataclass(frozen=True, slots=True)
class ProfileBin:
    low: float
    high: float
    volume: float
    up_volume: float
    """Volume from bars that closed at or above their open."""


def volume_profile(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    volumes: Sequence[float],
    bins: int = 24,
) -> list[ProfileBin]:
    if not highs:
        return []
    lo, hi = min(lows), max(highs)
    if hi <= lo:
        total = sum(volumes)
        rose = sum(v for o, c, v in zip(opens, closes, volumes, strict=True) if c >= o)
        return [ProfileBin(lo, hi, total, rose)]
    width = (hi - lo) / bins
    vol = [0.0] * bins
    up = [0.0] * bins
    for o, h, low, c, v in zip(opens, highs, lows, closes, volumes, strict=True):
        if v <= 0:
            continue
        rising = c >= o
        if h <= low:  # a flat bar: all its volume in one bin
            i = min(int((low - lo) / width), bins - 1)
            vol[i] += v
            up[i] += v if rising else 0.0
            continue
        first, last = int((low - lo) / width), min(int((h - lo) / width), bins - 1)
        for i in range(first, last + 1):
            overlap = min(h, lo + (i + 1) * width) - max(low, lo + i * width)
            if overlap <= 0:
                continue
            share = v * overlap / (h - low)
            vol[i] += share
            up[i] += share if rising else 0.0
    return [ProfileBin(lo + i * width, lo + (i + 1) * width, vol[i], up[i]) for i in range(bins)]


@dataclass(frozen=True, slots=True)
class Candles:
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]


def heikin_ashi(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float], closes: Sequence[float]
) -> Candles:
    out = Candles([], [], [], [])
    for i, (o, h, lo, c) in enumerate(zip(opens, highs, lows, closes, strict=True)):
        ha_close = (o + h + lo + c) / 4
        ha_open = (o + c) / 2 if i == 0 else (out.open[-1] + out.close[-1]) / 2
        out.open.append(ha_open)
        out.close.append(ha_close)
        out.high.append(max(h, ha_open, ha_close))
        out.low.append(min(lo, ha_open, ha_close))
    return out
