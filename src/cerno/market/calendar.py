# SPDX-License-Identifier: AGPL-3.0-or-later
"""NYSE trading calendar, maintained in code (MD-24).

Holidays follow NYSE Rule 7.2: a holiday on Saturday is observed the Friday before (except
New Year's Day, which is then not observed), on Sunday the Monday after. Early closes
(13:00) are the day after Thanksgiving, and July 3 / December 24 when they fall Monday to
Thursday. Unscheduled closures are listed in `SPECIAL_CLOSURES`; add new ones as the
exchange announces them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from functools import cache
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
PRE_OPEN = time(4, 0)
OPEN = time(9, 30)
CLOSE = time(16, 0)
EARLY_CLOSE = time(13, 0)
POST_CLOSE = time(20, 0)
EARLY_POST_CLOSE = time(17, 0)
JUNETEENTH_FROM = 2022

SPECIAL_CLOSURES: dict[date, str] = {
    date(2001, 9, 11): "September 11 attacks",
    date(2001, 9, 12): "September 11 attacks",
    date(2001, 9, 13): "September 11 attacks",
    date(2001, 9, 14): "September 11 attacks",
    date(2004, 6, 11): "National Day of Mourning (Ronald Reagan)",
    date(2007, 1, 2): "National Day of Mourning (Gerald Ford)",
    date(2012, 10, 29): "Hurricane Sandy",
    date(2012, 10, 30): "Hurricane Sandy",
    date(2018, 12, 5): "National Day of Mourning (George H. W. Bush)",
    date(2025, 1, 9): "National Day of Mourning (Jimmy Carter)",
}


class MarketState(StrEnum):
    PRE = "pre"
    OPEN = "open"
    POST = "post"
    CLOSED = "closed"


def easter(year: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    j = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * j) // 451
    month = (h + j - 7 * m + 114) // 31
    day = (h + j - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th (1-based) `weekday` (Mon=0) of the month; n = -1 for the last."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    nxt = date(year + month // 12, month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(day: date) -> date | None:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


@cache
def holidays(year: int) -> dict[date, str]:
    """Full-day closures in `year` (observed dates)."""
    out: dict[date, str] = {}
    new_year = date(year, 1, 1)
    if new_year.weekday() != 5:  # Saturday: not observed (Rule 7.2)
        out[_observed(new_year) or new_year] = "New Year's Day"
    out[_nth_weekday(year, 1, 0, 3)] = "Martin Luther King Jr. Day"
    out[_nth_weekday(year, 2, 0, 3)] = "Washington's Birthday"
    out[easter(year) - timedelta(days=2)] = "Good Friday"
    out[_nth_weekday(year, 5, 0, -1)] = "Memorial Day"
    if year >= JUNETEENTH_FROM:
        out[_observed(date(year, 6, 19)) or date(year, 6, 19)] = "Juneteenth"
    out[_observed(date(year, 7, 4)) or date(year, 7, 4)] = "Independence Day"
    out[_nth_weekday(year, 9, 0, 1)] = "Labor Day"
    out[_nth_weekday(year, 11, 3, 4)] = "Thanksgiving Day"
    out[_observed(date(year, 12, 25)) or date(year, 12, 25)] = "Christmas Day"
    # Next year's New Year's Day on a Saturday is not observed on Dec 31 (Rule 7.2).
    out.update({d: reason for d, reason in SPECIAL_CLOSURES.items() if d.year == year})
    return out


def holiday(day: date) -> str | None:
    return holidays(day.year).get(day)


def early_close(day: date) -> bool:
    if not is_session(day):
        return False
    thanksgiving = _nth_weekday(day.year, 11, 3, 4)
    return day == thanksgiving + timedelta(days=1) or (
        (day.month, day.day) in {(7, 3), (12, 24)} and day.weekday() <= 3
    )


def is_session(day: date) -> bool:
    return day.weekday() < 5 and holiday(day) is None


def close_time(day: date) -> time:
    return EARLY_CLOSE if early_close(day) else CLOSE


def session_bounds(day: date) -> tuple[datetime, datetime]:
    """Regular-session open and close of a trading day (aware, New York)."""
    return (
        datetime.combine(day, OPEN, NEW_YORK),
        datetime.combine(day, close_time(day), NEW_YORK),
    )


def previous_session(day: date) -> date:
    """The last trading day strictly before `day`."""
    d = day - timedelta(days=1)
    while not is_session(d):
        d -= timedelta(days=1)
    return d


def next_session(day: date) -> date:
    """The first trading day strictly after `day`."""
    d = day + timedelta(days=1)
    while not is_session(d):
        d += timedelta(days=1)
    return d


def sessions_between(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if is_session(d):
            out.append(d)
        d += timedelta(days=1)
    return out


@dataclass(frozen=True, slots=True)
class MarketStatus:
    state: MarketState
    session: date
    """Today if it trades, else the next trading day."""
    opens_at: datetime
    closes_at: datetime
    early_close: bool
    holiday: str | None
    """Why today is closed, if it is a weekday holiday."""
    next_change: datetime
    """When `state` next changes."""


def status(now: datetime) -> MarketStatus:
    local = now.astimezone(NEW_YORK)
    today = local.date()
    session = today if is_session(today) else next_session(today)
    opens, closes = session_bounds(session)
    pre = datetime.combine(session, PRE_OPEN, NEW_YORK)
    post_end = datetime.combine(
        session, EARLY_POST_CLOSE if early_close(session) else POST_CLOSE, NEW_YORK
    )
    if session != today or local < pre:
        state, change = MarketState.CLOSED, pre
    elif local < opens:
        state, change = MarketState.PRE, opens
    elif local < closes:
        state, change = MarketState.OPEN, closes
    elif local < post_end:
        state, change = MarketState.POST, post_end
    else:
        nxt = next_session(today)
        state, change = MarketState.CLOSED, datetime.combine(nxt, PRE_OPEN, NEW_YORK)
    reason = holiday(today) if today.weekday() < 5 else None
    return MarketStatus(state, session, opens, closes, early_close(session), reason, change)
