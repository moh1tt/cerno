# SPDX-License-Identifier: AGPL-3.0-or-later
"""Peer-set discovery and comparable-table stats (EQ-90, EQ-91).

All data comes from DuckDB; no provider calls are made here, so the endpoint is fast
even when the user is offline or provider keys are absent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from cerno.fundamentals.store import Basis
from cerno.quant import valuation as v
from cerno.securities.resolve import Found
from cerno.securities.stats import key_stats
from cerno.securities.valuation import _source as _fundamentals_source
from cerno.storage.duck import DuckDB

MAX_AUTO = 20
"""Maximum auto-discovered peers before user additions."""
CAP_BAND = 10.0
"""Auto-peers must have market cap within [subject / CAP_BAND, subject * CAP_BAND]."""
FUNDAMENTALS_QUARTERS = 20


@dataclass(frozen=True, slots=True)
class PeerStats:
    symbol: str
    name: str
    is_subject: bool
    price: float | None
    market_cap: float | None
    pe_ttm: float | None
    ps_ttm: float | None
    ev_ebitda: float | None
    div_yield: float | None
    beta: float | None


@dataclass(frozen=True, slots=True)
class PeerSet:
    peers: list[PeerStats]
    """Subject first, then auto-discovered, then user-added extras."""
    auto_count: int
    """Number of auto-discovered peers (not counting the subject or user extras)."""
    industry_id: str | None
    """Raw taxonomy industry id of the subject, None when unclassified."""


def _ev_ebitda(
    duck: DuckDB, found: Found, market_cap: float | None, as_of: datetime
) -> float | None:
    try:
        src = _fundamentals_source(
            duck, found.issuer_id, as_of, Basis.LATEST, FUNDAMENTALS_QUARTERS
        )
        f = src.known(as_of)
        ev = v.enterprise_value(market_cap, f.debt, f.cash)
        return v.ratio(ev, f.ebitda)
    except Exception:
        return None


def _stats_for(
    duck: DuckDB, found: Found, name: str, is_subject: bool, as_of: datetime
) -> PeerStats:
    stats = key_stats(duck, found, as_of)
    mc = stats.values.get("market_cap")
    return PeerStats(
        symbol=found.ticker,
        name=name,
        is_subject=is_subject,
        price=stats.price,
        market_cap=mc,
        pe_ttm=stats.values.get("pe_ttm"),
        ps_ttm=stats.values.get("ps_ttm"),
        ev_ebitda=_ev_ebitda(duck, found, mc, as_of),
        div_yield=stats.values.get("dividend_yield_ttm"),
        beta=stats.values.get("beta_2y"),
    )


def _industry_id(duck: DuckDB, found: Found) -> str | None:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT i.industry FROM security s JOIN issuer i ON i.id = s.issuer_id WHERE s.id = ?",
            [found.security_id],
        ).fetchone()
    return str(row[0]) if row and row[0] else None


def _auto_candidates(
    duck: DuckDB,
    industry_id: str,
    exclude_security_id: str,
    extra_exclude: set[str],
) -> list[tuple[Found, str]]:
    """Active, non-ETF, priced securities in the same industry (excluding the subject)."""
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT s.id, s.ticker, s.issuer_id, i.name FROM issuer i "
            "JOIN security s ON s.issuer_id = i.id "
            "WHERE i.industry = ? AND s.id != ? AND s.active = true "
            "AND s.bars_to IS NOT NULL AND coalesce(s.type, '') != 'etf'",
            [industry_id, exclude_security_id],
        ).fetchall()
    return [
        (Found(str(r[0]), str(r[1]), str(r[2])), str(r[3]))
        for r in rows
        if str(r[0]) not in extra_exclude
    ]


def _cap_distance(p: PeerStats, subject_cap: float | None) -> float:
    if p.market_cap is None or not subject_cap:
        return float("inf")
    return abs(p.market_cap - subject_cap) / subject_cap


def compute_peer_set(
    duck: DuckDB,
    found: Found,
    subject_name: str,
    extra_peers: list[tuple[Found, str]],
    exclude_ids: set[str],
    as_of: datetime,
) -> PeerSet:
    """Compute stats for the subject plus its auto and user-added peers.

    extra_peers: (Found, name) for user-added symbols.
    exclude_ids: security ids to omit from auto discovery (user-removed peers).
    """
    subject = _stats_for(duck, found, subject_name, True, as_of)

    industry_id = _industry_id(duck, found)
    auto_peers: list[PeerStats] = []

    if industry_id:
        raw = _auto_candidates(duck, industry_id, found.security_id, exclude_ids)
        candidates = [_stats_for(duck, f, name, False, as_of) for f, name in raw]

        # Filter by market cap band
        subj_cap = subject.market_cap
        if subj_cap and subj_cap > 0:
            lo, hi = subj_cap / CAP_BAND, subj_cap * CAP_BAND
            candidates = [
                p for p in candidates if p.market_cap is None or lo <= p.market_cap <= hi
            ]

        # Closest by market cap first, cap at MAX_AUTO
        candidates.sort(key=lambda p: _cap_distance(p, subject.market_cap))
        auto_peers = candidates[:MAX_AUTO]

    seen = {subject.symbol} | {p.symbol for p in auto_peers}
    extras = [
        _stats_for(duck, f, name, False, as_of)
        for f, name in extra_peers
        if f.ticker not in seen
    ]

    return PeerSet(
        peers=[subject, *auto_peers, *extras],
        auto_count=len(auto_peers),
        industry_id=industry_id,
    )


def percentile_ranks(peers: list[PeerStats], metric: str) -> dict[str, float | None]:
    """Rank each peer on `metric`; returns {symbol: 0..1} or None if no value."""
    values = [(p.symbol, getattr(p, metric)) for p in peers]
    valid = [(sym, v) for sym, v in values if v is not None]
    n = len(valid)
    if n <= 1:
        return {sym: None for sym, _ in values}
    sorted_syms = [sym for sym, _ in sorted(valid, key=lambda x: x[1])]
    ranks = {sym: i / (n - 1) for i, sym in enumerate(sorted_syms)}
    return {sym: ranks.get(sym) for sym, _ in values}
