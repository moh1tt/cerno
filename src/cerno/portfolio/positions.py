# SPDX-License-Identifier: AGPL-3.0-or-later
"""Position ledger: compute holdings from transaction history (PF-2).

Uses average-cost-basis accounting. Split adjustments are applied in-place.
Cash transactions (kind="cash") are tracked separately as a cash balance.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from cerno.storage.models import Txn

CASH_SYMBOL = "__CASH__"


@dataclass
class Position:
    symbol: str
    quantity: float = 0.0
    cost_basis: float = 0.0  # total cost basis (not adjusted for unrealized)
    realized_pnl: float = 0.0
    dividends: float = 0.0

    @property
    def avg_cost(self) -> float:
        return self.cost_basis / self.quantity if self.quantity > 1e-9 else 0.0


@dataclass
class LedgerResult:
    positions: dict[str, Position]  # symbol → Position (open only)
    closed: dict[str, Position]  # symbol → closed position (realized P&L only)
    cash_balance: float  # net cash deposited / withdrawn
    total_realized_pnl: float
    total_dividends: float
    first_date: datetime | None
    last_date: datetime | None


def compute_positions(txns: Sequence[Txn]) -> LedgerResult:
    """Compute open positions and realized P&L from an ordered transaction list."""
    if not txns:
        return LedgerResult(
            positions={},
            closed={},
            cash_balance=0.0,
            total_realized_pnl=0.0,
            total_dividends=0.0,
            first_date=None,
            last_date=None,
        )

    all_positions: dict[str, Position] = {}
    cash_balance = 0.0
    dates = sorted(t.trade_date for t in txns)

    for txn in sorted(txns, key=lambda t: t.trade_date):
        if txn.kind == "cash":
            cash_balance += txn.quantity * txn.price
            continue

        p = all_positions.setdefault(txn.symbol, Position(symbol=txn.symbol))

        if txn.kind == "buy":
            p.cost_basis += txn.quantity * txn.price + txn.fees
            p.quantity += txn.quantity

        elif txn.kind == "sell":
            avg = p.avg_cost
            p.realized_pnl += (txn.price - avg) * txn.quantity - txn.fees
            p.quantity = max(0.0, p.quantity - txn.quantity)
            p.cost_basis = avg * p.quantity  # remaining shares at same avg cost

        elif txn.kind == "dividend":
            # quantity = shares held at ex-date; price = dividend per share
            amount = txn.quantity * txn.price
            p.dividends += amount
            cash_balance += amount

        elif txn.kind == "split":
            # quantity encodes the ratio (e.g. 4.0 = 4-for-1 split)
            ratio = txn.quantity
            if ratio > 0 and p.quantity > 1e-9:
                p.quantity *= ratio
                # cost_basis stays the same; avg_cost per share halves
                # (avg_cost property is derived, so nothing to change explicitly)

    open_positions = {s: p for s, p in all_positions.items() if p.quantity > 1e-6}
    closed_positions = {s: p for s, p in all_positions.items() if p.quantity <= 1e-6}

    total_realized = sum(p.realized_pnl for p in all_positions.values())
    total_dividends = sum(p.dividends for p in all_positions.values())

    return LedgerResult(
        positions=open_positions,
        closed=closed_positions,
        cash_balance=cash_balance,
        total_realized_pnl=total_realized,
        total_dividends=total_dividends,
        first_date=dates[0],
        last_date=dates[-1],
    )
