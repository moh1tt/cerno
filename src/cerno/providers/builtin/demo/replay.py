# SPDX-License-Identifier: AGPL-3.0-or-later
"""Demo market replay (MD-25): bundled minutes, time-shifted so the market is always "now".

The 780 stored minutes (two sessions, starting and ending at the last daily close) loop
forever on the wall clock. Within a minute the price glides from the bar's open to its
close with a small deterministic wiggle inside the bar's high/low, so ticks look alive
yet every value is reproducible for a given instant.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from cerno.plugin_sdk.schemas import Bar, Quote
from cerno.providers.builtin.demo.synth import LOOP_MINUTES, SESSION_MINUTES, Ohlcv, weekdays_ending

NEW_YORK = ZoneInfo("America/New_York")
LOOP_SECONDS = LOOP_MINUTES * 60


def session_dates(n: int, now: datetime) -> list[date]:
    """Dates for the `n` stored daily sessions: the last one is the weekday before today (NY)."""
    today = now.astimezone(NEW_YORK).date()
    return weekdays_ending(today - timedelta(days=1), n)


def position(now: datetime) -> tuple[int, float]:
    """(minute index in the loop, fraction of that minute elapsed)."""
    seconds = now.timestamp() % LOOP_SECONDS
    return int(seconds // 60), (seconds % 60) / 60


def _phase(symbol: str) -> float:
    return int.from_bytes(hashlib.sha256(symbol.encode()).digest()[:4], "big") / 2**32


def price_at(symbol: str, bar: Ohlcv, frac: float) -> float:
    base = bar.open + (bar.close - bar.open) * frac
    wiggle = (bar.high - bar.low) / 4 * math.sin(2 * math.pi * (3 * frac + _phase(symbol)))
    return round(min(bar.high, max(bar.low, base + wiggle)), 2)


def quote_at(
    symbol: str, minutes: Sequence[Ohlcv], last_daily_close: float, now: datetime
) -> Quote:
    k, frac = position(now)
    start = 0 if k < SESSION_MINUTES else SESSION_MINUTES
    last = price_at(symbol, minutes[k], frac)
    done = minutes[start:k]
    tick = max(0.01, round(last * 0.0001, 2))
    return Quote(
        symbol=symbol,
        ts=now.astimezone(UTC),
        last=last,
        bid=round(last - tick, 2),
        ask=round(last + tick, 2),
        open=minutes[start].open,
        high=max([b.high for b in done] + [last]),
        low=min([b.low for b in done] + [last]),
        prev_close=last_daily_close if start == 0 else minutes[SESSION_MINUTES - 1].close,
        volume=float(round(sum(b.volume for b in done) + minutes[k].volume * frac)),
        venue="DEMO",
    )


def minute_bars(
    minutes: Sequence[Ohlcv], now: datetime, start: datetime, end: datetime, interval: int
) -> list[Bar]:
    """Completed minutes of the last full loop ending at `now`, bucketed to `interval`."""
    k, _ = position(now)
    current = now.astimezone(UTC).replace(second=0, microsecond=0)
    out: dict[datetime, list[Ohlcv]] = {}
    for back in range(1, LOOP_MINUTES + 1):
        ts = current - timedelta(minutes=back)
        if not start <= ts < end:
            continue
        bucket = ts - timedelta(minutes=(ts.hour * 60 + ts.minute) % interval)
        out.setdefault(bucket, []).append(minutes[(k - back) % LOOP_MINUTES])
    bars: list[Bar] = []
    for bucket in sorted(out):
        group = out[bucket][::-1]  # oldest first
        bars.append(
            Bar(
                ts=bucket,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
            )
        )
    return bars
