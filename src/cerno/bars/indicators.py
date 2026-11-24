# SPDX-License-Identifier: AGPL-3.0-or-later
"""Indicator specs for chart requests (EQ-11): parse `kind[:param...]`, say how many earlier
bars each needs to warm up, and evaluate them on a bar window (formulas in
`cerno.quant.technicals`)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from cerno.quant import technicals as ta

MAX_SPECS = 8
"""Six indicators (EQ-11) plus Heikin-Ashi candles and a volume profile."""


class Kind(StrEnum):
    SMA = "sma"
    EMA = "ema"
    BOLLINGER = "bb"
    VWAP = "vwap"
    RSI = "rsi"
    MACD = "macd"
    ATR = "atr"
    OBV = "obv"
    VOLUME_PROFILE = "vp"
    HEIKIN_ASHI = "ha"


@dataclass(frozen=True, slots=True)
class Param:
    default: float
    low: float
    high: float
    integer: bool = True


PARAMS: dict[Kind, tuple[Param, ...]] = {
    Kind.SMA: (Param(20, 2, 400),),
    Kind.EMA: (Param(20, 2, 400),),
    Kind.BOLLINGER: (Param(20, 2, 400), Param(2, 0.5, 5, integer=False)),
    Kind.VWAP: (),
    Kind.RSI: (Param(14, 2, 100),),
    Kind.MACD: (Param(12, 2, 100), Param(26, 3, 200), Param(9, 2, 100)),
    Kind.ATR: (Param(14, 2, 100),),
    Kind.OBV: (),
    Kind.VOLUME_PROFILE: (Param(24, 4, 100),),
    Kind.HEIKIN_ASHI: (),
}


class SpecError(ValueError):
    pass


def _fmt(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:g}"


@dataclass(frozen=True, slots=True)
class Spec:
    kind: Kind
    params: tuple[float, ...]

    @property
    def id(self) -> str:
        """Canonical form, defaults filled in: `bb` → `bb:20:2`."""
        return ":".join([self.kind.value, *(_fmt(p) for p in self.params)])

    @property
    def warmup(self) -> int:
        """Bars before the window the values at its start depend on (EMAs and Wilder
        averages converge within about four to five periods)."""
        p = [int(x) for x in self.params]
        match self.kind:
            case Kind.SMA | Kind.BOLLINGER:
                return p[0]
            case Kind.EMA:
                return 4 * p[0]
            case Kind.RSI | Kind.ATR:
                return 5 * p[0]
            case Kind.MACD:
                return 4 * p[1] + p[2]
            case Kind.HEIKIN_ASHI:
                return 20
            case _:
                return 0  # anchored at the window's first bar


def parse(text: str) -> Spec:
    head, *rest = text.strip().lower().split(":")
    try:
        kind = Kind(head)
    except ValueError:
        raise SpecError(f"unknown indicator {head!r}") from None
    defs = PARAMS[kind]
    if len(rest) > len(defs):
        raise SpecError(f"{kind.value} takes at most {len(defs)} parameter(s)")
    values: list[float] = []
    for i, d in enumerate(defs):
        if i < len(rest) and rest[i] != "":
            try:
                v = float(rest[i])
            except ValueError:
                raise SpecError(f"{text}: {rest[i]!r} is not a number") from None
        else:
            v = d.default
        if d.integer and v != int(v):
            raise SpecError(f"{text}: parameter {i + 1} must be a whole number")
        if not d.low <= v <= d.high:
            raise SpecError(f"{text}: parameter {i + 1} must be {_fmt(d.low)}-{_fmt(d.high)}")
        values.append(v)
    if kind is Kind.MACD and values[0] >= values[1]:
        raise SpecError(f"{text}: the fast period must be shorter than the slow one")
    return Spec(kind, tuple(values))


def parse_all(texts: Sequence[str]) -> list[Spec]:
    specs: list[Spec] = []
    for text in texts:
        for part in text.split(","):  # `ind=sma:50,rsi` and repeated `ind=` both work
            if part.strip():
                spec = parse(part)
                if spec not in specs:
                    specs.append(spec)
    if len(specs) > MAX_SPECS:
        raise SpecError(f"at most {MAX_SPECS} indicators per chart")
    return specs


@dataclass(frozen=True, slots=True)
class Series:
    """Oldest-first bars: `start` is the index of the first bar the chart shows; earlier
    ones only warm indicators up."""

    open: Sequence[float]
    high: Sequence[float]
    low: Sequence[float]
    close: Sequence[float]
    volume: Sequence[float]
    start: int = 0
    sessions: Sequence[date] | None = None
    """New York session of each bar (intraday: VWAP restarts each session)."""


@dataclass(frozen=True, slots=True)
class Result:
    spec: Spec
    lines: dict[str, ta.Line]
    """One value per shown bar."""
    profile: list[ta.ProfileBin] | None = None


def evaluate(spec: Spec, s: Series) -> Result:
    n = s.start
    p = [int(x) for x in spec.params]

    def tail(line: ta.Line) -> ta.Line:
        return line[n:]

    def shown(values: Sequence[float]) -> list[float]:
        return list(values[n:])

    match spec.kind:
        case Kind.SMA:
            return Result(spec, {"value": tail(ta.sma(s.close, p[0]))})
        case Kind.EMA:
            return Result(spec, {"value": tail(ta.ema(s.close, p[0]))})
        case Kind.BOLLINGER:
            b = ta.bollinger(s.close, p[0], spec.params[1])
            return Result(
                spec, {"upper": tail(b.upper), "middle": tail(b.middle), "lower": tail(b.lower)}
            )
        case Kind.RSI:
            return Result(spec, {"value": tail(ta.rsi(s.close, p[0]))})
        case Kind.MACD:
            m = ta.macd(s.close, p[0], p[1], p[2])
            return Result(
                spec,
                {"macd": tail(m.macd), "signal": tail(m.signal), "histogram": tail(m.histogram)},
            )
        case Kind.ATR:
            return Result(spec, {"value": tail(ta.atr(s.high, s.low, s.close, p[0]))})
        case Kind.HEIKIN_ASHI:
            c = ta.heikin_ashi(s.open, s.high, s.low, s.close)
            return Result(
                spec,
                {
                    "open": tail(list(c.open)),
                    "high": tail(list(c.high)),
                    "low": tail(list(c.low)),
                    "close": tail(list(c.close)),
                },
            )
        case Kind.VWAP:
            sessions = list(s.sessions[n:]) if s.sessions is not None else None
            line = ta.vwap(shown(s.high), shown(s.low), shown(s.close), shown(s.volume), sessions)
            return Result(spec, {"value": line})
        case Kind.OBV:
            return Result(spec, {"value": ta.obv(shown(s.close), shown(s.volume))})
        case Kind.VOLUME_PROFILE:
            bins = ta.volume_profile(
                shown(s.open), shown(s.high), shown(s.low), shown(s.close), shown(s.volume), p[0]
            )
            return Result(spec, {}, bins)
