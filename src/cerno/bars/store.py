# SPDX-License-Identifier: AGPL-3.0-or-later
"""Daily bars in DuckDB (MD-30, MD-32, MD-33, MD-44).

`bar_1d` keeps RAW prices; splits and dividends sit in `corporate_action`. Reads apply the
adjustment factors from `cerno.quant.adjust` (as DuckDB ASOF joins against the breakpoints),
aggregate to weeks or months in DuckDB, and add a point-in-time market cap: raw close times
cover-page shares outstanding as known on that day.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo

from cerno.jobs.universe import stage_rows
from cerno.market.calendar import is_session, previous_session
from cerno.plugin_sdk.schemas import Adjustment, Bar, Dividend, Split
from cerno.quant.adjust import Breakpoint, DividendEvent, SplitEvent, breakpoints
from cerno.storage.duck import DuckDB

NEW_YORK = ZoneInfo("America/New_York")
BARS_READY = time(17, 0)
"""Providers publish the day's final bar by about 17:00 New York time."""


class Timeframe(StrEnum):
    DAY = "1d"
    WEEK = "1w"
    MONTH = "1M"


def last_close(now: datetime) -> date:
    """The latest session whose daily bar should exist: today after 17:00 New York time on a
    trading day, else the trading day before (NYSE calendar, MD-24)."""
    local = now.astimezone(NEW_YORK)
    today = local.date()
    if is_session(today) and local.time() >= BARS_READY:
        return today
    return previous_session(today)


@dataclass(frozen=True, slots=True)
class BarsState:
    security_id: str
    first: date | None
    last: date | None
    fetched_at: datetime | None
    provider: str | None
    complete: bool
    actions_at: datetime | None


@dataclass(frozen=True, slots=True)
class BarRow:
    day: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    market_cap: float | None


def _utc(epoch: float | None) -> datetime | None:
    return datetime.fromtimestamp(epoch, UTC) if epoch is not None else None


def state(duck: DuckDB, security_id: str) -> BarsState:
    with duck.cursor() as cur:
        row = cur.execute(
            # epoch(): TIMESTAMPTZ results would need pytz.
            "SELECT bars_from, bars_to, epoch(bars_at), bars_provider, "
            "coalesce(bars_complete, false), epoch(actions_at) FROM security WHERE id = ?",
            [security_id],
        ).fetchone()
    if row is None:
        return BarsState(security_id, None, None, None, None, False, None)
    return BarsState(security_id, row[0], row[1], _utc(row[2]), row[3], bool(row[4]), _utc(row[5]))


# --- write -----------------------------------------------------------------------------


def write_daily(
    duck: DuckDB,
    security_id: str,
    provider: str,
    bars: Sequence[Bar],
    now: datetime,
    *,
    complete: bool = False,
) -> int:
    """Upsert raw daily bars and widen the security's stored range. `complete`: the provider
    has nothing older (the backfill is done). Returns rows written."""
    rows = [
        (b.ts.astimezone(UTC).date() if b.ts.tzinfo else b.ts.date(),
         b.open, b.high, b.low, b.close, b.volume)
        for b in bars
        if b.close > 0
    ]  # fmt: skip
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            if rows:
                stage_rows(
                    cur,
                    "stage_bar",
                    "date DATE, o DOUBLE, h DOUBLE, l DOUBLE, c DOUBLE, v DOUBLE",
                    rows,
                )
                cur.execute(
                    "INSERT OR REPLACE INTO bar_1d (security_id, date, o, h, l, c, v, provider) "
                    "SELECT ?, date, o, h, l, c, v, ? FROM stage_bar",
                    [security_id, provider],
                )
            first = min((r[0] for r in rows), default=None)
            last = max((r[0] for r in rows), default=None)
            cur.execute(
                "UPDATE security SET "
                "bars_from = CASE WHEN ? IS NULL THEN bars_from "
                "ELSE least(coalesce(bars_from, ?), ?) END, "
                "bars_to = CASE WHEN ? IS NULL THEN bars_to "
                "ELSE greatest(coalesce(bars_to, ?), ?) END, "
                "bars_at = ?, bars_provider = coalesce(?, bars_provider), "
                "bars_complete = coalesce(bars_complete, false) OR ? WHERE id = ?",
                [first, first, first, last, last, last, now, provider if rows else None,
                 complete, security_id],
            )  # fmt: skip
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return len(rows)


def clear(duck: DuckDB, security_id: str) -> None:
    """Forget a security's bars and corporate actions (e.g. demo data once a real provider
    is configured), so the next fetch starts over."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            cur.execute("DELETE FROM bar_1d WHERE security_id = ?", [security_id])
            cur.execute("DELETE FROM corporate_action WHERE security_id = ?", [security_id])
            cur.execute(
                "UPDATE security SET bars_from = NULL, bars_to = NULL, bars_at = NULL, "
                "bars_provider = NULL, bars_complete = false, actions_at = NULL WHERE id = ?",
                [security_id],
            )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


def write_actions(
    duck: DuckDB,
    security_id: str,
    provider: str,
    splits: Sequence[Split] | None,
    dividends: Sequence[Dividend] | None,
    now: datetime,
) -> None:
    """Replace a security's splits and/or dividends (providers send the full history; None
    leaves that kind alone) and stamp the fetch."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            for kind, events in (("split", splits), ("dividend", dividends)):
                if events is None:
                    continue
                cur.execute(
                    "DELETE FROM corporate_action WHERE security_id = ? AND kind = ?",
                    [security_id, kind],
                )
                rows = (
                    [(s.ex_date, s.numerator / s.denominator, None) for s in splits or ()
                     if s.numerator > 0 and s.denominator > 0]
                    if kind == "split"
                    else [(d.ex_date, None, d.amount) for d in dividends or () if d.amount > 0]
                )  # fmt: skip
                if rows:
                    stage_rows(
                        cur, "stage_action", "ex_date DATE, ratio DOUBLE, amount DOUBLE", rows
                    )
                    cur.execute(
                        "INSERT OR REPLACE INTO corporate_action "
                        "(security_id, ex_date, kind, ratio, amount, provider) "
                        "SELECT ?, ex_date, ?, ratio, amount, ? FROM stage_action",
                        [security_id, kind, provider],
                    )
            cur.execute("UPDATE security SET actions_at = ? WHERE id = ?", [now, security_id])
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


# --- read ------------------------------------------------------------------------------


def adjustment_points(duck: DuckDB, security_id: str, adjust: Adjustment) -> list[Breakpoint]:
    if adjust is Adjustment.RAW:
        return []
    with duck.cursor() as cur:
        actions = cur.execute(
            "SELECT ex_date, kind, ratio, amount FROM corporate_action WHERE security_id = ?",
            [security_id],
        ).fetchall()
        closes = cur.execute(
            # The raw close of the last session before each dividend's ex-date.
            "SELECT a.ex_date, b.c FROM corporate_action a ASOF JOIN bar_1d b "
            "ON b.security_id = a.security_id AND a.ex_date > b.date "
            "WHERE a.security_id = ? AND a.kind = 'dividend'",
            [security_id],
        ).fetchall()
    splits = [SplitEvent(r[0], float(r[2])) for r in actions if r[1] == "split" and r[2]]
    dividends = [DividendEvent(r[0], float(r[3])) for r in actions if r[1] == "dividend" and r[3]]
    return breakpoints(adjust, splits, dividends, {r[0]: float(r[1]) for r in closes})


def read_daily(
    duck: DuckDB,
    security_id: str,
    issuer_id: str | None,
    start: date,
    end: date,
    adjust: Adjustment = Adjustment.SPLIT,
    tf: Timeframe = Timeframe.DAY,
) -> list[BarRow]:
    """Bars in [start, end], oldest first. Weekly/monthly bars are dated by their first
    session; market cap is the period's last raw close times the shares known then."""
    points = adjustment_points(duck, security_id, adjust)
    with duck.cursor() as cur:
        stage_rows(
            cur,
            "stage_factor",
            "ex_before DATE, pf DOUBLE, vf DOUBLE",
            [(p.before, p.price, p.volume) for p in points],
        )
        daily = (
            "SELECT b.date, b.o * coalesce(f.pf, 1) AS o, b.h * coalesce(f.pf, 1) AS h, "
            "b.l * coalesce(f.pf, 1) AS l, b.c * coalesce(f.pf, 1) AS c, "
            "b.v * coalesce(f.vf, 1) AS v, b.c AS raw_c "
            "FROM bar_1d b ASOF LEFT JOIN stage_factor f ON b.date < f.ex_before "
            "WHERE b.security_id = ? AND b.date BETWEEN ? AND ?"
        )
        # Shares become known when filed (or on their as-of date if no filing date).
        shares = (
            "SELECT coalesce(CAST(timezone('America/New_York', filed_at) AS DATE), as_of) "
            "AS known, arg_max(shares, as_of) AS shares FROM shares_outstanding "
            "WHERE issuer_id = ? GROUP BY known"
        )
        if tf is Timeframe.DAY:
            grouped = f"SELECT date AS t, o, h, l, c, v, raw_c, date AS last_day FROM ({daily})"  # noqa: S608
        else:
            unit = "week" if tf is Timeframe.WEEK else "month"
            grouped = (
                f"SELECT min(date) AS t, arg_min(o, date) AS o, max(h) AS h, min(l) AS l, "  # noqa: S608
                f"arg_max(c, date) AS c, sum(v) AS v, arg_max(raw_c, date) AS raw_c, "
                f"max(date) AS last_day FROM ({daily}) GROUP BY date_trunc('{unit}', date)"
            )
        rows = cur.execute(
            f"SELECT g.t, g.o, g.h, g.l, g.c, g.v, g.raw_c * s.shares FROM ({grouped}) g "  # noqa: S608 - constant fragments
            f"ASOF LEFT JOIN ({shares}) s ON g.last_day >= s.known ORDER BY g.t",
            [security_id, start, end, issuer_id or ""],
        ).fetchall()
    return [
        BarRow(r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]),
               float(r[6]) if r[6] is not None else None)
        for r in rows
    ]  # fmt: skip
