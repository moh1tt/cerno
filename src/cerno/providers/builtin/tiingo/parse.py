# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure Tiingo-JSON → core-schema conversions (no I/O)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time
from typing import Any

import httpx

from cerno.plugin_sdk import AuthError, PlanRestrictedError, ProviderError
from cerno.plugin_sdk.schemas import (
    Adjustment,
    Bar,
    Dividend,
    NewsItem,
    Profile,
    Quote,
    SecurityRef,
    Split,
)

_FRACTION = re.compile(r"\.(\d{6})\d+")
SECURITY_TYPES = {"Stock": "common", "ETF": "etf", "Mutual Fund": "fund"}


def classify(r: httpx.Response) -> ProviderError | None:
    """Tiingo answers bad tokens and paid-only endpoints alike with 401/403 + `detail`."""
    try:
        detail = str(r.json().get("detail") or "")
    except (ValueError, AttributeError):
        return None
    text = detail.lower()
    if "token" in text and ("invalid" in text or "not found" in text or "provide" in text):
        return AuthError("Tiingo rejected the API token")
    if r.status_code in (401, 403) and any(
        w in text for w in ("permission", "plan", "upgrade", "power")
    ):
        return PlanRestrictedError("Tiingo: your plan doesn't include this data")
    return None


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _day(value: Any) -> date | None:
    try:
        return (
            date.fromisoformat(value[:10]) if isinstance(value, str) and len(value) >= 10 else None
        )
    except ValueError:
        return None


def ts(value: str) -> datetime:
    return datetime.fromisoformat(_FRACTION.sub(r".\1", value)).astimezone(UTC)


def profile(body: dict[str, Any]) -> Profile | None:
    if not body.get("ticker") or not body.get("name"):
        return None
    return Profile(
        symbol=str(body["ticker"]).upper(),
        name=body["name"],
        exchange=body.get("exchangeCode") or None,
        description=(body.get("description") or "").strip() or None,
    )


def search(rows: list[dict[str, Any]], limit: int) -> list[SecurityRef]:
    out = []
    for row in rows:
        if row.get("countryCode") not in (None, "US") or not row.get("ticker"):
            continue
        out.append(
            SecurityRef(
                symbol=str(row["ticker"]).upper(),
                name=row.get("name") or row["ticker"],
                security_type=SECURITY_TYPES.get(row.get("assetType") or ""),
                figi=row.get("openFIGI") or None,
                active=bool(row.get("isActive", True)),
            )
        )
        if len(out) >= limit:
            break
    return out


def bars(rows: list[dict[str, Any]], adjust: Adjustment) -> list[Bar]:
    """Daily prices. Tiingo's `adj*` fields are split- *and* dividend-adjusted, so a
    split-only series is rebuilt from raw prices and `splitFactor`."""
    parsed = []
    for row in rows:
        day = _day(row.get("date"))
        raw = [_num(row.get(k)) for k in ("open", "high", "low", "close", "volume")]
        if day is None or any(v is None for v in raw):
            continue
        parsed.append((day, row, [float(v) for v in raw if v is not None]))
    parsed.sort(key=lambda item: item[0])

    out: list[Bar] = []
    factor = 1.0  # product of splits that happen *after* the current row
    for day, row, (o, h, lo, c, v) in reversed(parsed):
        adj_close = _num(row.get("adjClose"))
        if adjust is Adjustment.TOTAL:
            values = [
                _num(row.get(k)) for k in ("adjOpen", "adjHigh", "adjLow", "adjClose", "adjVolume")
            ]
            if any(x is None for x in values):
                continue
            o, h, lo, c, v = (float(x) for x in values if x is not None)
        elif adjust is Adjustment.SPLIT:
            o, h, lo, c, v = o / factor, h / factor, lo / factor, c / factor, v * factor
        out.append(Bar(ts=datetime.combine(day, time(), UTC), open=o, high=h, low=lo, close=c,
                       volume=v, adj_close=adj_close))  # fmt: skip
        split = _num(row.get("splitFactor")) or 1.0
        if split != 1.0:
            factor *= split
    out.reverse()
    return out


def intraday(rows: list[dict[str, Any]]) -> list[Bar]:
    """IEX intraday bars; volume is IEX-venue only (Tiingo omits it on some plans)."""
    out = []
    for row in rows:
        stamp = row.get("date")
        o, h, lo, c = (_num(row.get(k)) for k in ("open", "high", "low", "close"))
        if not isinstance(stamp, str) or o is None or h is None or lo is None or c is None:
            continue
        out.append(Bar(ts=ts(stamp), open=o, high=h, low=lo, close=c,
                       volume=_num(row.get("volume")) or 0.0))  # fmt: skip
    return sorted(out, key=lambda b: b.ts)


def splits(rows: list[dict[str, Any]]) -> list[Split]:
    out = []
    for row in rows:
        day, factor = _day(row.get("date")), _num(row.get("splitFactor"))
        if day is None or factor is None or factor == 1.0 or factor <= 0:
            continue
        if factor >= 1:
            out.append(Split(ex_date=day, numerator=factor, denominator=1.0))
        else:  # reverse split, e.g. 0.1 → 1-for-10
            out.append(Split(ex_date=day, numerator=1.0, denominator=round(1 / factor, 6)))
    return sorted(out, key=lambda s: s.ex_date)


def dividends(rows: list[dict[str, Any]]) -> list[Dividend]:
    out = [
        Dividend(ex_date=day, amount=cash)
        for row in rows
        if (day := _day(row.get("date"))) is not None and (cash := _num(row.get("divCash")))
    ]
    return sorted(out, key=lambda d: d.ex_date)


def quote(row: dict[str, Any]) -> Quote | None:
    last = _num(row.get("last")) or _num(row.get("tngoLast"))
    stamp = row.get("lastSaleTimestamp") or row.get("timestamp")
    if not last or not stamp or not row.get("ticker"):
        return None
    return Quote(
        symbol=str(row["ticker"]).upper(),
        ts=ts(stamp),
        last=last,
        bid=_num(row.get("bidPrice")) or None,
        ask=_num(row.get("askPrice")) or None,
        open=_num(row.get("open")),
        high=_num(row.get("high")),
        low=_num(row.get("low")),
        prev_close=_num(row.get("prevClose")),
        venue="IEX",  # IEX-only volume is not the day's volume: leave it out
    )


def news(rows: list[dict[str, Any]]) -> list[NewsItem]:
    out = []
    for row in rows:
        if not (row.get("id") and row.get("title") and row.get("url") and row.get("publishedDate")):
            continue
        out.append(
            NewsItem(
                id=f"tiingo:{row['id']}",
                title=row["title"],
                url=row["url"],
                published_at=ts(row["publishedDate"]),
                source=row.get("source") or None,
                summary=row.get("description") or None,
                symbols=sorted({str(t).upper() for t in row.get("tickers") or []}),
            )
        )
    return out
