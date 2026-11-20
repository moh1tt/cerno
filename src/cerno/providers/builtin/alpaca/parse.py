# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure Alpaca-JSON → core-schema conversions (no I/O)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from cerno.plugin_sdk import AuthError, ProviderError, RateLimitedError
from cerno.plugin_sdk.schemas import Bar, Dividend, NewsItem, Quote, SecurityRef, Split

NEW_YORK = ZoneInfo("America/New_York")
_FRACTION = re.compile(r"\.(\d{6})\d+")
EXCHANGES = {"NASDAQ", "NYSE", "ARCA", "AMEX", "BATS", "NYSEARCA"}
# Alpaca stream error codes: https://docs.alpaca.markets/docs/streaming-market-data
STREAM_AUTH_CODES = {401, 402, 404, 409}
STREAM_LIMIT_CODES = {405, 406, 429}


def ts(value: str) -> datetime:
    """RFC 3339 with up to nanoseconds → aware UTC datetime (Python keeps microseconds)."""
    return datetime.fromisoformat(_FRACTION.sub(r".\1", value)).astimezone(UTC)


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def session_date(value: str) -> datetime:
    """Daily bars are stamped at New York midnight; normalize to the date at 00:00 UTC."""
    return datetime.combine(ts(value).astimezone(NEW_YORK).date(), time(), UTC)


def snapshot(symbol: str, body: dict[str, Any], *, iex: bool) -> Quote | None:
    trade = body.get("latestTrade") or body.get("latest_trade") or {}
    quote = body.get("latestQuote") or body.get("latest_quote") or {}
    daily = body.get("dailyBar") or body.get("daily_bar") or {}
    prev = body.get("prevDailyBar") or body.get("prev_daily_bar") or {}
    last = _num(trade.get("p"))
    if last is None or not trade.get("t"):
        return None
    return Quote(
        symbol=symbol,
        ts=ts(trade["t"]),
        last=last,
        bid=_num(quote.get("bp")) or None,
        ask=_num(quote.get("ap")) or None,
        open=_num(daily.get("o")),
        high=_num(daily.get("h")),
        low=_num(daily.get("l")),
        prev_close=_num(prev.get("c")),
        # IEX-only volume is a small slice of the consolidated tape: don't present it as volume.
        volume=None if iex else _num(daily.get("v")),
        venue="IEX" if iex else None,
    )


def bars(rows: list[dict[str, Any]], *, daily: bool, total_return: bool) -> list[Bar]:
    out = []
    for row in rows:
        values = [_num(row.get(k)) for k in ("o", "h", "l", "c", "v")]
        if not row.get("t") or any(v is None for v in values):
            continue
        o, h, lo, c, v = (float(x) for x in values if x is not None)
        out.append(
            Bar(
                ts=session_date(row["t"]) if daily else ts(row["t"]),
                open=o, high=h, low=lo, close=c, volume=v,
                adj_close=c if total_return else None,
            )
        )  # fmt: skip
    return out


def news(rows: list[dict[str, Any]]) -> list[NewsItem]:
    out = []
    for row in rows:
        if not (row.get("id") and row.get("headline") and row.get("url") and row.get("created_at")):
            continue
        out.append(
            NewsItem(
                id=f"alpaca:{row['id']}",
                title=row["headline"],
                url=row["url"],
                published_at=ts(row["created_at"]),
                source=(row.get("source") or "").title() or None,
                summary=row.get("summary") or None,
                symbols=sorted(set(row.get("symbols") or [])),
            )
        )
    return out


def assets(rows: list[dict[str, Any]]) -> list[SecurityRef]:
    out = []
    for row in rows:
        symbol, name = row.get("symbol"), row.get("name")
        if not symbol or not name or row.get("class", "us_equity") != "us_equity":
            continue
        out.append(
            SecurityRef(
                symbol=symbol,
                name=name,
                exchange=row.get("exchange") if row.get("exchange") in EXCHANGES else None,
                active=row.get("status") == "active",
            )
        )
    return out


def search(refs: list[SecurityRef], query: str, limit: int) -> list[SecurityRef]:
    """Exact ticker first, then ticker prefix, then name matches."""
    q = query.strip().upper()
    if not q:
        return []

    def rank(r: SecurityRef) -> int | None:
        name = r.name.upper()
        if r.symbol == q:
            return 0
        if r.symbol.startswith(q):
            return 1
        if name.startswith(q):
            return 2
        if q in name:
            return 3
        return None

    ranked = [(score, r) for r in refs if r.active and (score := rank(r)) is not None]
    ranked.sort(key=lambda pair: (pair[0], len(pair[1].symbol), pair[1].symbol))
    return [r for _, r in ranked[:limit]]


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) and value else None
    except ValueError:
        return None


def splits(body: dict[str, Any], symbol: str) -> list[Split]:
    actions = body.get("corporate_actions") or {}
    out = []
    for kind in ("forward_splits", "reverse_splits"):
        for row in actions.get(kind) or []:
            ex, new, old = (
                _day(row.get("ex_date")),
                _num(row.get("new_rate")),
                _num(row.get("old_rate")),
            )
            if row.get("symbol") == symbol and ex and new and old:
                out.append(Split(ex_date=ex, numerator=new, denominator=old))
    return sorted(out, key=lambda s: s.ex_date)


def dividends(body: dict[str, Any], symbol: str) -> list[Dividend]:
    actions = body.get("corporate_actions") or {}
    out = []
    for row in actions.get("cash_dividends") or []:
        ex, rate = _day(row.get("ex_date")), _num(row.get("rate"))
        if row.get("symbol") == symbol and ex and rate is not None:
            out.append(
                Dividend(
                    ex_date=ex,
                    amount=rate,
                    pay_date=_day(row.get("payable_date")),
                    record_date=_day(row.get("record_date")),
                )
            )
    return sorted(out, key=lambda d: d.ex_date)


class StreamState:
    """Merges trade and quote messages; emits a Quote for every trade."""

    def __init__(self, *, iex: bool) -> None:
        self._venue = "IEX" if iex else None
        self._book: dict[str, tuple[float | None, float | None]] = {}
        self.authenticated = False

    def handle(self, messages: list[dict[str, Any]]) -> list[Quote]:
        out: list[Quote] = []
        for m in messages:
            kind = m.get("T")
            if kind == "error":
                raise _stream_error(m)
            if kind == "success" and m.get("msg") == "authenticated":
                self.authenticated = True
            elif kind == "q" and m.get("S"):
                self._book[m["S"]] = (_num(m.get("bp")) or None, _num(m.get("ap")) or None)
            elif kind == "t" and m.get("S") and _num(m.get("p")) and m.get("t"):
                bid, ask = self._book.get(m["S"], (None, None))
                out.append(
                    Quote(symbol=m["S"], ts=ts(m["t"]), last=float(m["p"]), bid=bid, ask=ask,
                          venue=self._venue)
                )  # fmt: skip
        return out


def _stream_error(m: dict[str, Any]) -> ProviderError:
    code, msg = m.get("code"), str(m.get("msg") or "stream error")
    if code in STREAM_AUTH_CODES:
        return AuthError(f"Alpaca stream: {msg}")
    if code in STREAM_LIMIT_CODES:
        return RateLimitedError(f"Alpaca stream: {msg}")
    return ProviderError(f"Alpaca stream: {msg}")
