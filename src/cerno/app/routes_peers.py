# SPDX-License-Identifier: AGPL-3.0-or-later
"""Peers tab data (EQ-90, EQ-91): comparable table with auto peer-set and percentile ranks."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk.capabilities import Capability
from cerno.providers import ProviderLayer
from cerno.reference.taxonomy import taxonomy
from cerno.securities.peers import compute_peer_set, percentile_ranks
from cerno.securities.resolve import Found, lookup, resolve
from cerno.storage import Storage
from cerno.storage.duck import DuckDB

router = APIRouter(prefix="/api/v1", tags=["peers"])

NEEDS = [Capability.BARS_DAILY, Capability.FUNDAMENTALS_FACTS_ASREPORTED]

METRICS = ("market_cap", "pe_ttm", "ps_ttm", "ev_ebitda", "div_yield", "beta")


class PctOut(BaseModel):
    market_cap: float | None = None
    pe_ttm: float | None = None
    ps_ttm: float | None = None
    ev_ebitda: float | None = None
    div_yield: float | None = None
    beta: float | None = None


class PeerOut(BaseModel):
    symbol: str
    name: str
    is_subject: bool = Field(description="True for the ticker being viewed.")
    is_extra: bool = Field(description="True for user-added peers (not auto-discovered).")
    price: float | None = None
    market_cap: float | None = None
    pe_ttm: float | None = None
    ps_ttm: float | None = None
    ev_ebitda: float | None = None
    div_yield: float | None = None
    beta: float | None = None
    pct: PctOut = Field(description="Percentile rank (0-1) within the displayed peer set.")


class PeersOut(BaseModel):
    symbol: str
    sector: str | None = None
    industry: str | None = None
    peers: list[PeerOut]
    auto_count: int = Field(
        description="Number of auto-discovered peers (excludes subject and extras)."
    )


def _name(duck: DuckDB, found: Found) -> str:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT i.name FROM security s JOIN issuer i ON i.id = s.issuer_id WHERE s.id = ?",
            [found.security_id],
        ).fetchone()
    return str(row[0]) if row else found.ticker


def _taxonomy_names(industry_id: str | None) -> tuple[str | None, str | None]:
    if not industry_id:
        return None, None
    tax = taxonomy()
    ind = tax.industries.get(industry_id)
    if ind is None:
        return None, None
    sec = tax.sector_by_id.get(str(ind.sector_id)) if ind.sector_id is not None else None
    return (sec.name if sec else None), ind.name


@router.get("/peers/{symbol}", response_model=Envelope[PeersOut], operation_id="getPeers")
async def get_peers(
    request: Request,
    symbol: str,
    extra: Annotated[
        str | None,
        Query(description="Comma-separated symbols to add to the peer set."),
    ] = None,
    exclude: Annotated[
        str | None,
        Query(description="Comma-separated symbols to remove from the auto peer set."),
    ] = None,
) -> Envelope[PeersOut]:
    """Comparable table (EQ-91): auto peer set (same industry · similar size) plus user
    additions, with percentile ranks for each metric."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    now = datetime.now(UTC)

    found = await resolve(layer, storage.duck, symbol, now)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")

    # Resolve extra symbols concurrently (best-effort: skip unknowns)
    extra_syms = [s.strip().upper() for s in (extra or "").split(",") if s.strip()]
    exclude_set: set[str] = {s.strip().upper() for s in (exclude or "").split(",") if s.strip()}

    extra_founds: list[tuple[Found, str]] = []
    if extra_syms:
        results = await asyncio.gather(
            *[resolve(layer, storage.duck, s, now) for s in extra_syms],
            return_exceptions=True,
        )
        for _sym, res in zip(extra_syms, results, strict=False):
            if res is not None and not isinstance(res, BaseException):
                name = await asyncio.to_thread(_name, storage.duck, res)
                extra_founds.append((res, name))

    # Translate exclude symbols → security ids
    exclude_security_ids: set[str] = set()
    for sym_ex in exclude_set:
        ex_found = await asyncio.to_thread(lookup, storage.duck, sym_ex)
        if ex_found:
            exclude_security_ids.add(ex_found.security_id)

    subject_name = await asyncio.to_thread(_name, storage.duck, found)

    peer_set = await asyncio.to_thread(
        compute_peer_set,
        storage.duck,
        found,
        subject_name,
        extra_founds,
        exclude_security_ids,
        now,
    )

    # Compute percentile ranks per metric across all displayed peers
    ranks: dict[str, dict[str, float | None]] = {
        m: percentile_ranks(peer_set.peers, m) for m in METRICS
    }

    extra_symbols = {p.symbol for p in peer_set.peers[1 + peer_set.auto_count :]}

    peers_out = [
        PeerOut(
            symbol=p.symbol,
            name=p.name,
            is_subject=p.is_subject,
            is_extra=p.symbol in extra_symbols and not p.is_subject,
            price=p.price,
            market_cap=p.market_cap,
            pe_ttm=p.pe_ttm,
            ps_ttm=p.ps_ttm,
            ev_ebitda=p.ev_ebitda,
            div_yield=p.div_yield,
            beta=p.beta,
            pct=PctOut(
                market_cap=ranks["market_cap"].get(p.symbol),
                pe_ttm=ranks["pe_ttm"].get(p.symbol),
                ps_ttm=ranks["ps_ttm"].get(p.symbol),
                ev_ebitda=ranks["ev_ebitda"].get(p.symbol),
                div_yield=ranks["div_yield"].get(p.symbol),
                beta=ranks["beta"].get(p.symbol),
            ),
        )
        for p in peer_set.peers
    ]

    sector_name, industry_name = _taxonomy_names(peer_set.industry_id)

    return Envelope(
        data=PeersOut(
            symbol=found.ticker,
            sector=sector_name,
            industry=industry_name,
            peers=peers_out,
            auto_count=peer_set.auto_count,
        ),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS)),
    )
