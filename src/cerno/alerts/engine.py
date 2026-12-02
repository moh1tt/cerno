# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alert evaluation engine (P2-06, AL-1..AL-5).

Evaluates every enabled AlertRule against the latest data in the DuckDB
screen_row table. Fires AlertEvent rows and dispatches to notifier channels.
Runs as a batch job after the screener refresh (screen_row must be fresh).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from cerno.storage import Storage
from cerno.storage.models import AlertEvent, AlertRule

from .notifiers import build_notifiers

log = logging.getLogger(__name__)

# Fields available in screen_row that alerts can reference.
# Validated here so crafted definitions can't escape to DuckDB.
_SCREEN_FIELDS: frozenset[str] = frozenset(
    [
        "price",
        "pct_chg_1d",
        "pct_chg_1w",
        "pct_chg_1m",
        "pct_chg_3m",
        "pct_chg_ytd",
        "pct_chg_1y",
        "volume",
        "avg_vol_20d",
        "volume_ratio",
        "mkt_cap",
        "rsi_14",
        "beta",
        "revenue_ttm",
        "gross_margin",
        "operating_margin",
        "net_margin",
        "roe",
        "roa",
        "debt_equity",
        "quick_ratio",
        "pe_ttm",
        "ev_ebitda",
        "ps_ttm",
        "pb",
        "ev",
        "fcf_yield",
        "div_yield",
        "momentum_pct",
        "quality_pct",
        "value_pct",
        "growth_pct",
        "low_vol_pct",
        "cerno_score",
        "sentiment_score",
        "buzz_z",
        "surprise_z",
    ]
)

_VALID_OPS: frozenset[str] = frozenset([">=", "<=", ">", "<", "=", "!="])


def _safe_field(field: str) -> str:
    if field not in _SCREEN_FIELDS:
        raise ValueError(f"Unknown alert field: {field!r}")
    return field


def _safe_op(op: str) -> str:
    if op not in _VALID_OPS:
        raise ValueError(f"Invalid alert op: {op!r}")
    return op


def _op_to_sql(op: str) -> str:
    return "=" if op == "=" else op


def _eval_ticker(duck: Any, ticker: str, field: str, op: str, threshold: float) -> bool:
    """Return True if the named field satisfies the condition for this ticker."""
    f = _safe_field(field)
    o = _op_to_sql(_safe_op(op))

    sql = f"SELECT {f} FROM screen_row WHERE ticker = ?"  # noqa: S608
    with duck.cursor() as cur:
        cur.execute(sql, [ticker.upper()])
        row = cur.fetchone()
    if row is None or row[0] is None:
        return False
    val: float = float(row[0])
    if o == ">=":
        return val >= threshold
    if o == "<=":
        return val <= threshold
    if o == ">":
        return val > threshold
    if o == "<":
        return val < threshold
    if o == "=":
        return val == threshold
    if o == "!=":
        return val != threshold
    return False


def _tickers_for_watchlist(session: Session, watchlist_id: int) -> list[str]:
    from cerno.storage.models import WatchlistItem

    items = session.query(WatchlistItem).filter_by(watchlist_id=watchlist_id).all()
    return [i.symbol for i in items]


def _tickers_for_all(duck: Any) -> list[str]:
    with duck.cursor() as cur:
        cur.execute("SELECT ticker FROM screen_row")
        return [r[0] for r in cur.fetchall()]


def _cooldown_ok(rule: AlertRule) -> bool:
    if rule.last_fired_at is None:
        return True
    elapsed = datetime.now(UTC) - rule.last_fired_at.replace(tzinfo=UTC)
    return elapsed >= timedelta(minutes=rule.cooldown_minutes)


class AlertEngine:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    def evaluate_all(self) -> int:
        """Evaluate all enabled rules; return count of events fired."""
        with self._storage.sessions() as session:
            rules: list[AlertRule] = session.query(AlertRule).filter_by(enabled=True).all()
        fired = 0
        for rule in rules:
            try:
                fired += self._eval_rule(rule)
            except Exception:
                log.exception("Alert rule %d evaluation failed", rule.id)
        return fired

    def _eval_rule(self, rule: AlertRule) -> int:
        if not _cooldown_ok(rule):
            return 0

        defn = rule.definition
        field = defn.get("field", "")
        op = defn.get("op", ">=")
        threshold = float(defn.get("threshold", 0))

        if not field:
            return 0

        tickers: list[str]
        if rule.scope_kind == "ticker":
            tickers = [rule.scope_value.upper()] if rule.scope_value else []
        elif rule.scope_kind == "watchlist":
            try:
                wid = int(rule.scope_value)
            except ValueError:
                return 0
            with self._storage.sessions() as session:
                tickers = _tickers_for_watchlist(session, wid)
        else:
            tickers = _tickers_for_all(self._storage.duck)

        fired = 0
        channels = defn.get("channels", [{"kind": "in_app"}])
        for ticker in tickers:
            try:
                if _eval_ticker(self._storage.duck, ticker, field, op, threshold):
                    self._fire(rule, ticker, field, op, threshold, channels)
                    fired += 1
            except Exception:
                log.exception("Alert eval error for rule %d ticker %s", rule.id, ticker)

        if fired:
            with self._storage.sessions() as session:
                session.query(AlertRule).filter_by(id=rule.id).update(
                    {"last_fired_at": datetime.now(UTC)}
                )
                session.commit()

        return fired

    def _fire(
        self,
        rule: AlertRule,
        ticker: str,
        field: str,
        op: str,
        threshold: float,
        channels: list[dict[str, Any]],
    ) -> None:
        payload: dict[str, Any] = {
            "rule_name": rule.name,
            "alert_type": rule.alert_type,
            "ticker": ticker,
            "field": field,
            "op": op,
            "threshold": threshold,
            "message": f"{rule.name}: {ticker} {field} {op} {threshold}",
        }
        event = AlertEvent(
            rule_id=rule.id,
            ticker=ticker,
            payload=payload,
        )
        with self._storage.sessions() as session:
            session.add(event)
            session.commit()
            session.refresh(event)

        notifiers = build_notifiers(channels)
        if notifiers:
            asyncio.run(self._dispatch(notifiers, event, rule, payload))

    @staticmethod
    async def _dispatch(
        notifiers: list[Any],
        event: AlertEvent,
        rule: AlertRule,
        payload: dict[str, Any],
    ) -> None:
        await asyncio.gather(
            *(n.send(event, rule, payload) for n in notifiers),
            return_exceptions=True,
        )
