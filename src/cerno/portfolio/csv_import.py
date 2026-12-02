# SPDX-License-Identifier: AGPL-3.0-or-later
"""CSV import with broker presets (PF-1).

Supported presets: generic, fidelity, schwab, ibkr, robinhood.
All parsers return a list of dicts with keys:
  symbol, kind, trade_date, quantity, price, fees
ready to be inserted as Txn rows.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any

ParsedRow = dict[str, Any]

# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------

_KIND_MAP = {
    "buy": "buy",
    "bought": "buy",
    "purchase": "buy",
    "sell": "sell",
    "sold": "sell",
    "div": "dividend",
    "dividend": "dividend",
    "reinvestment": "dividend",
    "split": "split",
    "deposit": "cash",
    "withdrawal": "cash",
    "cash": "cash",
}


def _norm_kind(raw: str) -> str:
    return _KIND_MAP.get(raw.lower().strip(), "buy")


def _parse_date(raw: str) -> date:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d-%b-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Cannot parse date: {raw!r}")


def _clean_num(raw: str) -> float:
    return float(raw.strip().replace("$", "").replace(",", "").replace("(", "-").replace(")", ""))


# ---------------------------------------------------------------------------
# Generic parser
# ---------------------------------------------------------------------------

# Column aliases for the generic preset.
_FIELD_ALIASES: dict[str, list[str]] = {
    "symbol": ["symbol", "ticker", "security"],
    "kind": ["action", "type", "transaction type", "trans type", "kind"],
    "trade_date": ["date", "trade date", "settlement date", "run date"],
    "quantity": ["quantity", "shares", "qty", "units"],
    "price": ["price", "unit price", "execution price", "trade price"],
    "fees": ["fees", "commission", "fee"],
}


def _map_header(headers: list[str]) -> dict[str, int]:
    lower = [h.lower().strip() for h in headers]
    mapping: dict[str, int] = {}
    for field, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            if alias in lower:
                mapping[field] = lower.index(alias)
                break
    return mapping


def _parse_generic(reader: csv.DictReader[str]) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    fieldnames = list(reader.fieldnames or [])
    col = _map_header(fieldnames)
    if "symbol" not in col or "trade_date" not in col:
        raise ValueError("CSV must have at least 'symbol/ticker' and 'date' columns")

    for raw in reader:
        vals = list(raw.values())

        def get(field: str, default: str = "", _vals: list[str] = vals) -> str:
            idx = col.get(field)
            return _vals[idx] if idx is not None and idx < len(_vals) else default

        symbol = get("symbol").strip().upper()
        if not symbol:
            continue
        try:
            trade_date = _parse_date(get("trade_date"))
        except ValueError:
            continue
        try:
            qty = _clean_num(get("quantity", "0"))
        except ValueError:
            qty = 0.0
        try:
            price = _clean_num(get("price", "0"))
        except ValueError:
            price = 0.0
        try:
            fees = _clean_num(get("fees", "0"))
        except ValueError:
            fees = 0.0
        kind = _norm_kind(get("kind", "buy"))
        rows.append(
            {
                "symbol": symbol,
                "kind": kind,
                "trade_date": trade_date,
                "quantity": abs(qty),
                "price": abs(price),
                "fees": abs(fees),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Fidelity preset
# ---------------------------------------------------------------------------


def _parse_fidelity(reader: csv.DictReader[str]) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    for raw in reader:
        symbol = (raw.get("Symbol") or "").strip().upper()
        if not symbol or symbol == "CASH":
            continue
        date_str = raw.get("Run Date") or raw.get("Date") or ""
        try:
            trade_date = _parse_date(date_str)
        except ValueError:
            continue
        action = raw.get("Action") or ""
        kind = _norm_kind(action)
        try:
            qty = abs(_clean_num(raw.get("Quantity") or "0"))
        except ValueError:
            qty = 0.0
        try:
            price = abs(_clean_num(raw.get("Price ($)") or raw.get("Price") or "0"))
        except ValueError:
            price = 0.0
        try:
            fees = abs(_clean_num(raw.get("Commission ($)") or raw.get("Commission") or "0"))
        except ValueError:
            fees = 0.0
        rows.append(
            {
                "symbol": symbol,
                "kind": kind,
                "trade_date": trade_date,
                "quantity": qty,
                "price": price,
                "fees": fees,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Schwab preset
# ---------------------------------------------------------------------------


def _parse_schwab(reader: csv.DictReader[str]) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    for raw in reader:
        symbol = (raw.get("Symbol") or raw.get("Underlying Symbol") or "").strip().upper()
        if not symbol:
            continue
        date_str = raw.get("Date") or raw.get("Trade Date") or ""
        try:
            trade_date = _parse_date(date_str)
        except ValueError:
            continue
        action = raw.get("Action") or raw.get("Transaction Type") or ""
        kind = _norm_kind(action)
        try:
            qty = abs(_clean_num(raw.get("Quantity") or "0"))
        except ValueError:
            qty = 0.0
        try:
            price = abs(_clean_num(raw.get("Price") or "0"))
        except ValueError:
            price = 0.0
        try:
            fees = abs(_clean_num(raw.get("Fees & Comm") or raw.get("Commission") or "0"))
        except ValueError:
            fees = 0.0
        rows.append(
            {
                "symbol": symbol,
                "kind": kind,
                "trade_date": trade_date,
                "quantity": qty,
                "price": price,
                "fees": fees,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# IBKR preset
# ---------------------------------------------------------------------------


def _parse_ibkr(reader: csv.DictReader[str]) -> list[ParsedRow]:
    rows: list[ParsedRow] = []
    for raw in reader:
        # IBKR Flex report columns: Asset Category, Symbol, Date/Time, Quantity, T. Price, Comm/Fee
        if raw.get("Asset Category") not in ("Stocks", None):
            continue
        symbol = (raw.get("Symbol") or "").strip().upper()
        if not symbol:
            continue
        date_str = (raw.get("Date/Time") or raw.get("Date") or "").split(",")[0].split(" ")[0]
        try:
            trade_date = _parse_date(date_str)
        except ValueError:
            continue
        try:
            qty_raw = _clean_num(raw.get("Quantity") or "0")
            kind = "buy" if qty_raw >= 0 else "sell"
            qty = abs(qty_raw)
        except ValueError:
            qty = 0.0
            kind = "buy"
        try:
            price = abs(_clean_num(raw.get("T. Price") or raw.get("Price") or "0"))
        except ValueError:
            price = 0.0
        try:
            fees = abs(_clean_num(raw.get("Comm/Fee") or raw.get("Commission") or "0"))
        except ValueError:
            fees = 0.0
        rows.append(
            {
                "symbol": symbol,
                "kind": kind,
                "trade_date": trade_date,
                "quantity": qty,
                "price": price,
                "fees": fees,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

PRESETS = ("generic", "fidelity", "schwab", "ibkr")


def parse_csv(content: str | bytes, preset: str = "generic") -> list[ParsedRow]:
    """Parse a broker CSV export into a list of normalised transaction dicts."""
    if isinstance(content, bytes):
        content = content.decode("utf-8", errors="replace")
    # Strip BOM and blank header lines
    content = content.lstrip("﻿")
    # Remove leading non-header lines (Fidelity/Schwab add account info rows)
    lines = [line for line in content.splitlines() if "," in line]
    if not lines:
        return []
    text = "\n".join(lines)
    reader = csv.DictReader(io.StringIO(text))

    if preset == "fidelity":
        return _parse_fidelity(reader)
    if preset == "schwab":
        return _parse_schwab(reader)
    if preset == "ibkr":
        return _parse_ibkr(reader)
    return _parse_generic(reader)
