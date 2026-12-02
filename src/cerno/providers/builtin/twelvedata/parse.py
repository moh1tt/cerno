# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure Twelve Data JSON → core-schema conversions (no I/O)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from cerno.plugin_sdk import AuthError, PlanRestrictedError, ProviderError, RateLimitedError
from cerno.plugin_sdk.schemas import Bar, Profile, Quote, SecurityRef

_NY = ZoneInfo("America/New_York")

INSTRUMENT_TYPE: dict[str, str] = {
    "Common Stock": "common",
    "ETF": "etf",
    "Mutual Fund": "fund",
    "Preferred Stock": "preferred",
}


def check_error(body: Any) -> None:
    """Raise a typed SDK error when Twelve Data embeds an error in a 200 response."""
    if not isinstance(body, dict):
        return
    if body.get("status") != "error":
        return
    code = int(body.get("code", 0))
    msg = str(body.get("message", "Unknown error"))
    if code == 401:
        raise AuthError(f"Twelve Data: {msg}")
    if code == 403:
        raise PlanRestrictedError(f"Twelve Data: {msg}")
    if code == 429:
        raise RateLimitedError(f"Twelve Data: {msg}")
    raise ProviderError(f"Twelve Data error {code}: {msg}")


def _num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            pass
    return None


def _ts_daily(value: str) -> datetime:
    """Parse a date-only string like '2026-11-05' → midnight UTC."""
    return datetime.combine(date.fromisoformat(value[:10]), datetime.min.time(), UTC)


def _ts_intraday(value: str, exchange_tz: str | None) -> datetime:
    """Parse 'YYYY-MM-DD HH:MM:SS' in exchange timezone → UTC."""
    tz = ZoneInfo(exchange_tz) if exchange_tz else _NY
    try:
        naive = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S")
        return naive.replace(tzinfo=tz).astimezone(UTC)
    except ValueError:
        return datetime.fromisoformat(value).astimezone(UTC)


def bars(values: list[dict[str, Any]]) -> list[Bar]:
    """Daily OHLCV from /time_series (all fields are strings in the Twelve Data response)."""
    out = []
    for row in values:
        dt_str = row.get("datetime")
        o, h, lo, c = (_num(row.get(k)) for k in ("open", "high", "low", "close"))
        if not isinstance(dt_str, str) or any(x is None for x in (o, h, lo, c)):
            continue
        out.append(
            Bar(
                ts=_ts_daily(dt_str),
                open=float(o),  # type: ignore[arg-type]
                high=float(h),  # type: ignore[arg-type]
                low=float(lo),  # type: ignore[arg-type]
                close=float(c),  # type: ignore[arg-type]
                volume=_num(row.get("volume")) or 0.0,
            )
        )
    return sorted(out, key=lambda b: b.ts)


def intraday(values: list[dict[str, Any]], exchange_tz: str | None) -> list[Bar]:
    """Intraday OHLCV from /time_series."""
    out = []
    for row in values:
        dt_str = row.get("datetime")
        o, h, lo, c = (_num(row.get(k)) for k in ("open", "high", "low", "close"))
        if not isinstance(dt_str, str) or any(x is None for x in (o, h, lo, c)):
            continue
        out.append(
            Bar(
                ts=_ts_intraday(dt_str, exchange_tz),
                open=float(o),  # type: ignore[arg-type]
                high=float(h),  # type: ignore[arg-type]
                low=float(lo),  # type: ignore[arg-type]
                close=float(c),  # type: ignore[arg-type]
                volume=_num(row.get("volume")) or 0.0,
            )
        )
    return sorted(out, key=lambda b: b.ts)


def quote(row: dict[str, Any], symbol: str) -> Quote | None:
    """Parse a single quote object from /quote."""
    last = _num(row.get("close"))
    if last is None:
        return None
    # /quote returns "datetime" as "YYYY-MM-DD HH:MM:SS" (or just date for EOD)
    dt_raw = row.get("datetime", "")
    tz_str = row.get("exchange_timezone") or None
    try:
        ts = _ts_intraday(dt_raw, tz_str) if " " in str(dt_raw) else _ts_daily(str(dt_raw))
    except (ValueError, KeyError):
        ts = datetime.now(UTC)
    return Quote(
        symbol=symbol.upper(),
        ts=ts,
        last=last,
        open=_num(row.get("open")),
        high=_num(row.get("high")),
        low=_num(row.get("low")),
        prev_close=_num(row.get("previous_close")),
    )


def quotes(body: Any, symbols: list[str]) -> list[Quote]:
    """Handle both single-symbol and multi-symbol /quote responses."""
    out = []
    if isinstance(body, dict):
        # Single symbol: {"symbol": "AAPL", "close": "...", ...}
        # Multi symbol: {"AAPL": {"symbol": "AAPL", ...}, "MSFT": {...}}
        if "close" in body or "datetime" in body:
            sym = str(body.get("symbol", symbols[0] if symbols else "")).upper()
            q = quote(body, sym)
            if q is not None:
                out.append(q)
        else:
            for sym, row in body.items():
                if isinstance(row, dict) and row.get("status") != "error":
                    q = quote(row, sym)
                    if q is not None:
                        out.append(q)
    return out


def profile(body: dict[str, Any]) -> Profile | None:
    sym = body.get("symbol") or body.get("ticker")
    name = body.get("name")
    if not sym or not name:
        return None
    return Profile(
        symbol=str(sym).upper(),
        name=str(name),
        exchange=body.get("exchange") or None,
        description=(body.get("description") or "").strip() or None,
        sector=body.get("sector") or None,
        country=body.get("country") or None,
        website=body.get("website") or None,
    )


def search(body: Any, limit: int) -> list[SecurityRef]:
    rows = body.get("data", []) if isinstance(body, dict) else []
    out = []
    for row in rows:
        sym = row.get("symbol")
        if not sym:
            continue
        out.append(
            SecurityRef(
                symbol=str(sym).upper(),
                name=row.get("instrument_name") or str(sym),
                exchange=row.get("exchange") or None,
                security_type=INSTRUMENT_TYPE.get(row.get("instrument_type") or ""),
            )
        )
        if len(out) >= limit:
            break
    return out
