# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure Finnhub-JSON → core-schema conversions (no I/O)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from typing import Any, Literal

from cerno.plugin_sdk import AuthError, ProviderError
from cerno.plugin_sdk.schemas import (
    EarningsEvent,
    EarningsSurprise,
    InsiderTransaction,
    NewsItem,
    Profile,
    Quote,
    SecurityRef,
)

SECURITY_TYPES = {
    "Common Stock": "common",
    "ETP": "etf",
    "ADR": "adr",
    "REIT": "reit",
    "Closed-End Fund": "fund",
    "Preference": "preferred",
}
HOURS: dict[str, Literal["bmo", "amc", "dmh"]] = {"bmo": "bmo", "amc": "amc", "dmh": "dmh"}


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) and value else None
    except ValueError:
        return None


def _midnight(d: date) -> datetime:
    return datetime.combine(d, time(), UTC)


def quote(symbol: str, body: dict[str, Any]) -> Quote | None:
    """`/quote`. Finnhub answers unknown symbols with all-zero fields; return None then."""
    ts, last = body.get("t"), _num(body.get("c"))
    if not ts or not last:
        return None
    return Quote(
        symbol=symbol,
        ts=datetime.fromtimestamp(ts, UTC),
        last=last,
        open=_num(body.get("o")),
        high=_num(body.get("h")),
        low=_num(body.get("l")),
        prev_close=_num(body.get("pc")),
    )


def search(body: dict[str, Any], limit: int) -> list[SecurityRef]:
    out: list[SecurityRef] = []
    for row in body.get("result") or []:
        symbol = row.get("symbol") or ""
        if not symbol or ("." in symbol and not symbol.endswith((".A", ".B"))):
            continue  # foreign listings like "AAPL.MX"; keep US share classes
        out.append(
            SecurityRef(
                symbol=symbol,
                name=row.get("description") or symbol,
                security_type=SECURITY_TYPES.get(row.get("type") or ""),
            )
        )
        if len(out) >= limit:
            break
    return out


def profile(symbol: str, body: dict[str, Any]) -> Profile | None:
    if not body.get("name"):
        return None  # unknown symbols return {}
    return Profile(
        symbol=body.get("ticker") or symbol,
        name=body["name"],
        exchange=body.get("exchange") or None,
        country=body.get("country") or None,
        currency=body.get("currency") or None,
        industry=body.get("finnhubIndustry") or None,
        website=body.get("weburl") or None,
        ipo_date=_date(body.get("ipo")),
    )


def surprises(rows: list[dict[str, Any]]) -> list[EarningsSurprise]:
    out = []
    for row in rows:
        period = _date(row.get("period"))
        if period is None:
            continue
        out.append(
            EarningsSurprise(
                fiscal_period_end=period,
                eps_actual=_num(row.get("actual")),
                eps_estimate=_num(row.get("estimate")),
            )
        )
    return out


def earnings_calendar(body: dict[str, Any]) -> list[EarningsEvent]:
    out = []
    for row in body.get("earningsCalendar") or []:
        day = _date(row.get("date"))
        if day is None or not row.get("symbol"):
            continue
        out.append(
            EarningsEvent(
                symbol=row["symbol"],
                report_date=day,
                time=HOURS.get(row.get("hour") or "", "unknown"),
                eps_estimate=_num(row.get("epsEstimate")),
            )
        )
    return out


def news(rows: list[dict[str, Any]], symbol: str | None = None) -> list[NewsItem]:
    out = []
    for row in rows:
        ts, url, title = row.get("datetime"), row.get("url"), row.get("headline")
        if not (ts and url and title):
            continue
        related = [s for s in (row.get("related") or "").split(",") if s]
        symbols = sorted({*related, *([symbol] if symbol else [])})
        out.append(
            NewsItem(
                id=f"finnhub:{row.get('id') or url}",
                title=title,
                url=url,
                published_at=datetime.fromtimestamp(ts, UTC),
                source=row.get("source") or None,
                summary=row.get("summary") or None,
                symbols=symbols,
            )
        )
    return out


def insiders(body: dict[str, Any]) -> list[InsiderTransaction]:
    out = []
    for row in body.get("data") or []:
        day, change = _date(row.get("transactionDate")), _num(row.get("change"))
        if day is None or change is None or not row.get("transactionCode"):
            continue
        filed = _date(row.get("filingDate"))
        out.append(
            InsiderTransaction(
                insider_name=row.get("name") or "Unknown",
                transaction_date=day,
                code=row["transactionCode"],
                shares=change,  # signed like SEC Form 4 (P0-05): negative = disposed
                price=_num(row.get("transactionPrice")) or None,
                shares_after=_num(row.get("share")),
                filed_at=_midnight(filed) if filed else None,
            )
        )
    return out


def stream_frame(raw: str | bytes) -> list[Quote]:
    """One WS frame → the latest trade per symbol. Pings yield nothing; errors raise."""
    msg = json.loads(raw)
    kind = msg.get("type")
    if kind == "error":
        text = str(msg.get("msg") or "stream error")
        if any(hint in text.lower() for hint in ("subscrib", "key", "access")):
            raise AuthError(f"Finnhub stream: {text}")
        raise ProviderError(f"Finnhub stream: {text}")
    if kind != "trade":
        return []
    latest: dict[str, dict[str, Any]] = {}
    for trade in msg.get("data") or []:
        sym = trade.get("s")
        valid = sym and _num(trade.get("p")) and trade.get("t")
        if valid and (sym not in latest or trade["t"] >= latest[sym]["t"]):
            latest[sym] = trade
    return [
        Quote(symbol=sym, ts=datetime.fromtimestamp(t["t"] / 1000, UTC), last=float(t["p"]))
        for sym, t in latest.items()
    ]
