# SPDX-License-Identifier: AGPL-3.0-or-later
"""How long a normalized response stays fresh, per capability (03-architecture §5.3)."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from cerno.plugin_sdk import Capability

C = Capability

NEW_YORK = ZoneInfo("America/New_York")
DAILY_BARS_READY = time(17, 0)  # after the close + provider settlement

FIXED_TTL: dict[C, timedelta] = {
    C.REFERENCE_SEARCH: timedelta(days=1),
    C.REFERENCE_PROFILE: timedelta(days=7),
    C.REFERENCE_UNIVERSE: timedelta(days=1),
    C.REFERENCE_IDENTIFIERS: timedelta(days=7),
    C.REFERENCE_CUSIP: timedelta(days=7),
    C.QUOTES_SNAPSHOT: timedelta(seconds=5),
    C.BARS_INTRADAY: timedelta(minutes=1),
    C.FUNDAMENTALS_STATEMENTS: timedelta(days=1),
    C.FUNDAMENTALS_FACTS_ASREPORTED: timedelta(days=1),
    C.FUNDAMENTALS_SHARES: timedelta(days=1),
    C.ESTIMATES_CONSENSUS: timedelta(hours=12),
    C.ESTIMATES_SURPRISES: timedelta(hours=12),
    C.CORPORATE_SPLITS: timedelta(days=1),
    C.CORPORATE_DIVIDENDS: timedelta(days=1),
    C.CALENDAR_EARNINGS: timedelta(hours=6),
    C.OWNERSHIP_INSIDERS: timedelta(hours=12),
    C.OWNERSHIP_INSTITUTIONS: timedelta(days=1),
    C.OWNERSHIP_13F_DATASETS: timedelta(hours=12),
    C.NEWS_HEADLINES: timedelta(minutes=2),
    C.FILINGS_LIST: timedelta(minutes=10),
    C.FILINGS_LATEST: timedelta(minutes=1),
    C.FILINGS_DOCUMENT: timedelta(days=30),
    C.TRANSCRIPTS_GET: timedelta(days=30),
    C.SOCIAL_MENTIONS: timedelta(minutes=5),
    C.MACRO_SERIES: timedelta(hours=12),
    C.OPTIONS_EXPIRATIONS: timedelta(hours=1),
    C.OPTIONS_CHAIN: timedelta(minutes=5),
    C.OPTIONS_GREEKS: timedelta(minutes=1),
}
# Streams and LLM calls are never cached.
UNCACHED = frozenset(
    {C.QUOTES_STREAM, C.NEWS_STREAM, C.OWNERSHIP_13F_HOLDINGS, C.LLM_CHAT, C.LLM_EMBED}
)


def next_daily_bar_refresh(now: datetime) -> datetime:
    """Next weekday 17:00 New York time strictly after `now` (holidays: MD-24, later)."""
    local = now.astimezone(NEW_YORK)
    candidate = datetime.combine(local.date(), DAILY_BARS_READY, NEW_YORK)
    if candidate <= local:
        candidate += timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate


def expires_at(capability: C, now: datetime) -> datetime | None:
    """When a response fetched at `now` goes stale; None means don't cache."""
    if capability in UNCACHED:
        return None
    if capability is C.BARS_DAILY:
        return next_daily_bar_refresh(now)
    return now + FIXED_TTL[capability]
