# SPDX-License-Identifier: AGPL-3.0-or-later
"""Insider activity (EQ-71; methodology: "cluster buys = ≥3 insiders in 30 days").

Only open-market purchases (Form 4 code P) and sales (S) carry a signal; grants, option
exercises, tax withholding and gifts are listed but never counted as buying or selling.
A transaction is known once its Form 4 is public: `filed_at`, or two business days after the
trade (the filing deadline) when a provider gives no filing time."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from cerno.plugin_sdk.schemas import InsiderTransaction
from cerno.quant.registry import Metric, Unit, register

CLUSTER_DAYS = 30
CLUSTER_INSIDERS = 3
FILING_DAYS = 2
"""Form 4 is due within two business days of the trade."""

NET_VALUE = register(Metric(
    "insider_net_value", 1, "Insider net buying", Unit.USD,
    "Sum of open-market purchase value (code P) - open-market sale value (code S), "
    "shares × price, over the window",
    "Dollars insiders put in minus took out on the open market. Grants, option exercises "
    "and tax withholding are excluded.",
    "cerno.quant.insiders.net_value",
))  # fmt: skip
CLUSTER = register(Metric(
    "insider_cluster_buy", 1, "Cluster buy", Unit.NUMBER,
    "≥ 3 distinct insiders with open-market purchases (code P) within 30 days",
    "Several insiders buying at about the same time, with their own money.",
    "cerno.quant.insiders.clusters",
))  # fmt: skip

Side = Literal["buy", "sell", "other"]

CODE_LABELS: dict[str, str] = {
    "P": "Open-market buy",
    "S": "Open-market sale",
    "A": "Grant or award",
    "M": "Option exercise",
    "X": "Option exercise",
    "C": "Conversion",
    "F": "Tax withholding",
    "G": "Gift",
    "D": "Returned to company",
    "J": "Other",
    "W": "Inheritance",
    "I": "Discretionary",
}


def side(code: str) -> Side:
    return "buy" if code == "P" else "sell" if code == "S" else "other"


def value(t: InsiderTransaction) -> float | None:
    return abs(t.shares) * t.price if t.price and t.price > 0 else None


def known_at(t: InsiderTransaction) -> datetime:
    if t.filed_at is not None:
        return t.filed_at
    day, left = t.transaction_date, FILING_DAYS
    while left:
        day += timedelta(days=1)
        left -= day.weekday() < 5
    return datetime.combine(day, time(23, 59, 59), UTC)


def known(rows: Iterable[InsiderTransaction], cutoff: datetime) -> list[InsiderTransaction]:
    """Distinct transactions public at `cutoff`, newest trade first (amendments repeat rows)."""
    seen: set[tuple[object, ...]] = set()
    out: list[InsiderTransaction] = []
    for t in sorted(rows, key=lambda r: (r.transaction_date, known_at(r)), reverse=True):
        key = (t.insider_name.lower(), t.transaction_date, t.code, t.shares, t.price)
        if known_at(t) <= cutoff and key not in seen:
            seen.add(key)
            out.append(t)
    return out


def net_value(rows: Iterable[InsiderTransaction], start: date, end: date) -> float:
    total = 0.0
    for t in rows:
        v = value(t)
        if v is not None and start <= t.transaction_date <= end:
            total += v if side(t.code) == "buy" else -v if side(t.code) == "sell" else 0.0
    return total


@dataclass(frozen=True, slots=True)
class Month:
    month: date
    """First day of the month."""
    bought: float
    sold: float

    @property
    def net(self) -> float:
        return self.bought - self.sold


def _month(d: date) -> date:
    return d.replace(day=1)


def monthly(rows: Iterable[InsiderTransaction], end: date, months: int = 12) -> list[Month]:
    """Open-market buy and sale value per calendar month, oldest first, ending at `end`."""
    first = _month(end)
    for _ in range(months - 1):
        first = _month(first - timedelta(days=1))
    bought: dict[date, float] = {}
    sold: dict[date, float] = {}
    for t in rows:
        v = value(t)
        if v is None or not first <= t.transaction_date <= end:
            continue
        bucket = bought if side(t.code) == "buy" else sold if side(t.code) == "sell" else None
        if bucket is not None:
            m = _month(t.transaction_date)
            bucket[m] = bucket.get(m, 0.0) + v
    out, m = [], first
    while m <= end:
        out.append(Month(m, bought.get(m, 0.0), sold.get(m, 0.0)))
        m = _month(m + timedelta(days=32))
    return out


@dataclass(frozen=True, slots=True)
class Cluster:
    start: date
    end: date
    insiders: tuple[str, ...]


def clusters(rows: Sequence[InsiderTransaction]) -> list[Cluster]:
    """Maximal runs where ≥ 3 distinct insiders bought within any 30-day span, oldest first."""
    buys = sorted((t for t in rows if side(t.code) == "buy"), key=lambda t: t.transaction_date)
    found: list[Cluster] = []
    lo = 0
    for hi, t in enumerate(buys):
        while t.transaction_date - buys[lo].transaction_date > timedelta(days=CLUSTER_DAYS - 1):
            lo += 1
        names = {b.insider_name for b in buys[lo : hi + 1]}
        if len(names) < CLUSTER_INSIDERS:
            continue
        start = buys[lo].transaction_date
        if found and start <= found[-1].end:  # overlapping window: extend the cluster
            prev = found.pop()
            names |= set(prev.insiders)
            start = prev.start
        found.append(Cluster(start, t.transaction_date, tuple(sorted(names))))
    return found
