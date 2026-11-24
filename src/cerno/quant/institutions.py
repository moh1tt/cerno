# SPDX-License-Identifier: AGPL-3.0-or-later
"""Institutional holders (EQ-70) from Form 13F share positions.

A manager's position in a quarter is the sum of the share lines (no options, no principal
amounts) of its effective report for that quarter: the latest original or restatement
known by the cutoff, plus any "new holdings" amendments filed after it. Selecting those
reports is `cerno.institutions.store`; the arithmetic is here.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Literal

from cerno.quant.registry import Metric, Unit, register

TOP = 20

OWNERSHIP = register(Metric(
    "inst_ownership", 1, "Institutional ownership", Unit.FRACTION,
    "Σ shares in 13F share positions at quarter end ÷ shares outstanding at quarter end",
    "Share of the company that 13F filers (managers with over $100M in US equities) "
    "reported holding. Can exceed 100% when shares are lent and counted twice.",
    "cerno.quant.institutions.ownership",
))  # fmt: skip
CHANGE = register(Metric(
    "inst_holder_change", 1, "Change in position", Unit.SHARES,
    "Shares reported this quarter - shares reported the quarter before (0 if not reported)",
    "How many shares the manager added or sold since its previous 13F report.",
    "cerno.quant.institutions.change",
))  # fmt: skip

Status = Literal["new", "added", "reduced", "unchanged", "unreported"]
"""`unreported`: the manager filed no share positions at all the quarter before (e.g. an
empty report), so whether the position is new is unknown."""


@dataclass(frozen=True, slots=True)
class Position:
    filer_cik: str
    filer_name: str
    shares: float
    value_usd: float


@dataclass(frozen=True, slots=True)
class Holder:
    filer_cik: str
    filer_name: str
    shares: float
    value_usd: float
    change: float
    change_pct: float | None
    """Change ÷ previous shares; None for a new position."""
    status: Status


def ownership(held: float, outstanding: float | None) -> float | None:
    """Metric `inst_ownership`: None without a positive share count."""
    if outstanding is None or outstanding <= 0:
        return None
    return held / outstanding


def change(shares: float, previous: float | None) -> float:
    """Metric `inst_holder_change`."""
    return shares - (previous or 0.0)


def status(shares: float, previous: float | None) -> Status:
    if not previous:
        return "new"
    if shares > previous:
        return "added"
    if shares < previous:
        return "reduced"
    return "unchanged"


def top_holders(
    latest: Mapping[str, Position],
    previous: Mapping[str, Position] | None,
    n: int = TOP,
    reported_before: Collection[str] | None = None,
) -> list[Holder]:
    """The `n` largest positions this quarter (by shares, then name), with their change
    against the previous quarter. Without a previous quarter, changes are unknown and every
    holder counts as unchanged rather than new. `reported_before` (managers with any share
    positions the quarter before; default: those in `previous`) separates new positions from
    managers whose previous report is missing."""
    ranked = sorted(latest.values(), key=lambda p: (-p.shares, p.filer_name, p.filer_cik))[:n]
    out = []
    for p in ranked:
        if previous is None:
            out.append(Holder(p.filer_cik, p.filer_name, p.shares, p.value_usd, 0.0, None,
                              "unchanged"))  # fmt: skip
            continue
        before = previous.get(p.filer_cik)
        prev_shares = before.shares if before else None
        if before is None and reported_before is not None and p.filer_cik not in reported_before:
            out.append(Holder(p.filer_cik, p.filer_name, p.shares, p.value_usd, 0.0, None,
                              "unreported"))  # fmt: skip
            continue
        out.append(
            Holder(
                filer_cik=p.filer_cik,
                filer_name=p.filer_name,
                shares=p.shares,
                value_usd=p.value_usd,
                change=change(p.shares, prev_shares),
                change_pct=(p.shares - prev_shares) / prev_shares if prev_shares else None,
                status=status(p.shares, prev_shares),
            )
        )
    return out


def new_positions(
    latest: Mapping[str, Position],
    previous: Mapping[str, Position],
    reported_before: Collection[str] | None = None,
) -> int:
    """Managers with a position this quarter and none last quarter, among those that
    reported share positions last quarter (default: everyone)."""
    return sum(
        1
        for cik in latest
        if cik not in previous and (reported_before is None or cik in reported_before)
    )


def sold_out(
    latest: Mapping[str, Position],
    previous: Mapping[str, Position],
    reported_now: Collection[str] | None = None,
) -> int:
    """Managers that reported a position last quarter and none this quarter, among those
    that reported share positions this quarter (default: everyone)."""
    return sum(
        1 for cik in previous if cik not in latest and (reported_now is None or cik in reported_now)
    )
