# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure Polygon-JSON → core-schema conversions (no I/O)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from cerno.plugin_sdk.schemas import Bar, Dividend, NewsItem, Profile, SecurityRef, Split

NEW_YORK = ZoneInfo("America/New_York")
SECURITY_TYPES = {
    "CS": "common", "ETF": "etf", "ADRC": "adr", "PFD": "preferred", "ETN": "etn",
    "FUND": "fund", "WARRANT": "warrant", "RIGHT": "right", "UNIT": "unit",
}  # fmt: skip


def results(body: Any) -> list[dict[str, Any]]:
    rows = body.get("results") if isinstance(body, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _day(value: Any) -> date | None:
    try:
        return (
            date.fromisoformat(value[:10]) if isinstance(value, str) and len(value) >= 10 else None
        )
    except ValueError:
        return None


def daily_bars(rows: list[dict[str, Any]]) -> list[Bar]:
    """Daily aggregates. `t` is the window start in ms (midnight New York)."""
    out = []
    for row in rows:
        stamp = row.get("t")
        o, h, lo, c = (_num(row.get(k)) for k in ("o", "h", "l", "c"))
        if not isinstance(stamp, int) or o is None or h is None or lo is None or c is None:
            continue
        session = datetime.fromtimestamp(stamp / 1000, UTC).astimezone(NEW_YORK).date()
        out.append(Bar(ts=datetime.combine(session, time(), UTC), open=o, high=h, low=lo, close=c,
                       volume=_num(row.get("v")) or 0.0))  # fmt: skip
    return sorted(out, key=lambda b: b.ts)


def splits(rows: list[dict[str, Any]]) -> list[Split]:
    out = [
        Split(ex_date=day, numerator=to, denominator=frm)
        for row in rows
        if (day := _day(row.get("execution_date"))) is not None
        and (to := _num(row.get("split_to")))
        and (frm := _num(row.get("split_from")))
    ]
    return sorted(out, key=lambda s: s.ex_date)


def dividends(rows: list[dict[str, Any]]) -> list[Dividend]:
    out = [
        Dividend(ex_date=day, amount=cash, currency=str(row.get("currency") or "USD"),
                 pay_date=_day(row.get("pay_date")), record_date=_day(row.get("record_date")))
        for row in rows
        if (day := _day(row.get("ex_dividend_date"))) is not None
        and (cash := _num(row.get("cash_amount"))) is not None
    ]  # fmt: skip
    return sorted(out, key=lambda d: d.ex_date)


def profile(row: dict[str, Any]) -> Profile | None:
    if not row.get("ticker") or not row.get("name"):
        return None
    employees = row.get("total_employees")
    return Profile(
        symbol=str(row["ticker"]).upper(),
        name=row["name"],
        cik=row.get("cik") or None,
        exchange=row.get("primary_exchange") or None,
        country=(row.get("locale") or "").upper() or None,
        currency=(row.get("currency_name") or "").upper() or None,
        sic=str(row["sic_code"]) if row.get("sic_code") else None,
        industry=row.get("sic_description") or None,
        description=row.get("description") or None,
        website=row.get("homepage_url") or None,
        employees=employees if isinstance(employees, int) else None,
        ipo_date=_day(row.get("list_date")),
    )


def search(rows: list[dict[str, Any]], limit: int) -> list[SecurityRef]:
    return [
        SecurityRef(
            symbol=str(row["ticker"]).upper(),
            name=row.get("name") or row["ticker"],
            exchange=row.get("primary_exchange") or None,
            security_type=SECURITY_TYPES.get(row.get("type") or ""),
            figi=row.get("composite_figi") or None,
            active=bool(row.get("active", True)),
        )
        for row in rows
        if row.get("ticker")
    ][:limit]


def news(rows: list[dict[str, Any]]) -> list[NewsItem]:
    out = []
    for row in rows:
        title, url, stamp = row.get("title"), row.get("article_url"), row.get("published_utc")
        if not (row.get("id") and title and url and isinstance(stamp, str)):
            continue
        try:
            published = datetime.fromisoformat(stamp).astimezone(UTC)
        except ValueError:
            continue
        publisher = row.get("publisher")
        publisher = publisher if isinstance(publisher, dict) else {}
        out.append(
            NewsItem(
                id=f"polygon:{row['id']}",
                title=title,
                url=url,
                published_at=published,
                source=publisher.get("name") or None,
                summary=row.get("description") or None,
                symbols=sorted({str(t).upper() for t in row.get("tickers") or []}),
            )
        )
    return out
