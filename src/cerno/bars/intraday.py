# SPDX-License-Identifier: AGPL-3.0-or-later
"""Intraday bars in DuckDB: a rolling window of 1-minute bars (MD-31) with 5m/15m/1h
aggregation and adjustments computed on read (MD-32, MD-33).

`bar_1m` keeps RAW minutes as the provider sent them. `security.m1_from` is how far back the
window has been requested (bars or not), `m1_to` the newest stored minute, `m1_at` the last
fetch. Buckets are aligned to the 09:30 New York open, so hourly bars are 09:30-10:30, ...,
15:30-16:00.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from cerno.bars.store import adjustment_points
from cerno.jobs.universe import stage_rows
from cerno.plugin_sdk.schemas import Adjustment, Bar
from cerno.storage.duck import DuckDB


class IntradayTf(StrEnum):
    MIN1 = "1m"
    MIN5 = "5m"
    MIN15 = "15m"
    HOUR = "1h"

    @property
    def minutes(self) -> Literal[1, 5, 15, 60]:
        sizes: dict[str, Literal[1, 5, 15, 60]] = {"1m": 1, "5m": 5, "15m": 15, "1h": 60}
        return sizes[self.value]


@dataclass(frozen=True, slots=True)
class MinuteState:
    security_id: str
    covered_from: datetime | None
    """Oldest time requested from a provider (with or without bars)."""
    last: datetime | None
    """Newest stored minute."""
    fetched_at: datetime | None
    provider: str | None


@dataclass(frozen=True, slots=True)
class MinuteRow:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def _utc(epoch: float | None) -> datetime | None:
    return datetime.fromtimestamp(epoch, UTC) if epoch is not None else None


def state(duck: DuckDB, security_id: str) -> MinuteState:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT epoch(m1_from), epoch(m1_to), epoch(m1_at), m1_provider "
            "FROM security WHERE id = ?",
            [security_id],
        ).fetchone()
    if row is None:
        return MinuteState(security_id, None, None, None, None)
    return MinuteState(security_id, _utc(row[0]), _utc(row[1]), _utc(row[2]), row[3])


def write_minutes(
    duck: DuckDB,
    security_id: str,
    provider: str,
    bars: Sequence[Bar],
    requested_from: datetime,
    now: datetime,
) -> int:
    """Upsert minutes; extend the covered range back to `requested_from`."""
    rows = [
        (b.ts.astimezone(UTC).replace(tzinfo=None), b.open, b.high, b.low, b.close, b.volume)
        for b in bars
        if b.close > 0
    ]
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            if rows:
                stage_rows(
                    cur,
                    "stage_minute",
                    "ts TIMESTAMP, o DOUBLE, h DOUBLE, l DOUBLE, c DOUBLE, v DOUBLE",
                    rows,
                )
                cur.execute(
                    "INSERT OR REPLACE INTO bar_1m (security_id, ts, o, h, l, c, v, provider) "
                    "SELECT ?, timezone('UTC', ts), o, h, l, c, v, ? FROM stage_minute",
                    [security_id, provider],
                )
            last = max((b.ts for b in bars if b.close > 0), default=None)
            cur.execute(
                "UPDATE security SET m1_from = least(coalesce(m1_from, ?), ?), "
                "m1_to = CASE WHEN ? THEN greatest(coalesce(m1_to, ?), ?) ELSE m1_to END, "
                "m1_at = ?, m1_provider = coalesce(?, m1_provider) WHERE id = ?",
                [requested_from, requested_from, last is not None, last, last, now,
                 provider if rows else None, security_id],
            )  # fmt: skip
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return len(rows)


def clear(duck: DuckDB, security_id: str) -> None:
    """Forget a security's minutes (a gap too long to fill on open: start over)."""
    with duck.cursor() as cur:
        cur.execute("DELETE FROM bar_1m WHERE security_id = ?", [security_id])
        cur.execute(
            "UPDATE security SET m1_from = NULL, m1_to = NULL, m1_provider = NULL WHERE id = ?",
            [security_id],
        )


def prune(duck: DuckDB, before: datetime) -> int:
    """Drop minutes older than the window; returns rows deleted."""
    with duck.cursor() as cur:
        deleted = cur.execute("DELETE FROM bar_1m WHERE ts < ?", [before]).fetchone()
        cur.execute(
            "UPDATE security SET m1_from = greatest(m1_from, CAST(? AS TIMESTAMPTZ)) "
            "WHERE m1_from IS NOT NULL",
            [before],
        )
        cur.execute(
            "UPDATE security SET m1_to = NULL, m1_provider = NULL WHERE m1_to < ?", [before]
        )
    return int(deleted[0]) if deleted else 0


def read_intraday(
    duck: DuckDB,
    security_id: str,
    start: datetime,
    end: datetime,
    tf: IntradayTf = IntradayTf.MIN1,
    adjust: Adjustment = Adjustment.SPLIT,
    *,
    extended: bool = False,
) -> list[MinuteRow]:
    """Bars with start <= ts < end, oldest first, each stamped with its bucket's start.
    Regular session (09:30-16:00 New York) unless `extended`. A minute is adjusted by the
    actions whose ex-date is after its New York date."""
    points = adjustment_points(duck, security_id, adjust)
    session = "" if extended else "AND CAST(local AS TIME) BETWEEN '09:30' AND '15:59:59' "
    with duck.cursor() as cur:
        stage_rows(
            cur,
            "stage_factor",
            "ex_before DATE, pf DOUBLE, vf DOUBLE",
            [(p.before, p.price, p.volume) for p in points],
        )
        minutes = (
            "SELECT timezone('America/New_York', b.ts) AS local, "
            "b.o * coalesce(f.pf, 1) AS o, b.h * coalesce(f.pf, 1) AS h, "
            "b.l * coalesce(f.pf, 1) AS l, b.c * coalesce(f.pf, 1) AS c, "
            "b.v * coalesce(f.vf, 1) AS v "
            "FROM (SELECT *, CAST(timezone('America/New_York', ts) AS DATE) AS day FROM bar_1m "
            "WHERE security_id = ? AND ts >= ? AND ts < ?) b "
            "ASOF LEFT JOIN stage_factor f ON b.day < f.ex_before"
        )
        bucket = (
            f"time_bucket(INTERVAL '{tf.minutes} minutes', local, TIMESTAMP '2000-01-03 09:30:00')"
        )
        rows = cur.execute(
            f"SELECT epoch(timezone('America/New_York', {bucket})) AS t, "  # noqa: S608
            "arg_min(o, local), max(h), min(l), arg_max(c, local), sum(v) "
            f"FROM ({minutes}) WHERE true {session}GROUP BY {bucket} ORDER BY t",
            [security_id, start, end],
        ).fetchall()
    return [
        MinuteRow(datetime.fromtimestamp(r[0], UTC), float(r[1]), float(r[2]), float(r[3]),
                  float(r[4]), float(r[5]))
        for r in rows
    ]  # fmt: skip
