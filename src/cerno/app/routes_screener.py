# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screener endpoints (P2-05, SC-1..SC-6)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.quant.screener import (
    FIELDS,
    PRESETS,
    FilterChip,
    ScreenRow,
    Universe,
    chips_to_query,
    parse_query,
    run_screen,
    screen_coverage,
)
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["screener"])

# ---------------------------------------------------------------------------
# Output schemas
# ---------------------------------------------------------------------------


class FieldMetaOut(BaseModel):
    id: str
    label: str
    description: str
    category: str
    unit: str
    higher_is: str


class FieldsOut(BaseModel):
    fields: list[FieldMetaOut]


class ScreenRowOut(BaseModel):
    ticker: str
    name: str
    sector: str | None = None
    industry: str | None = None
    price: float | None = None
    pct_chg_1d: float | None = None
    pct_chg_1w: float | None = None
    pct_chg_1m: float | None = None
    pct_chg_3m: float | None = None
    pct_chg_ytd: float | None = None
    pct_chg_1y: float | None = None
    volume: float | None = None
    avg_vol_20d: float | None = None
    volume_ratio: float | None = None
    mkt_cap: float | None = None
    rsi_14: float | None = None
    beta: float | None = None
    revenue_ttm: float | None = None
    gross_margin: float | None = None
    operating_margin: float | None = None
    net_margin: float | None = None
    roe: float | None = None
    roa: float | None = None
    debt_equity: float | None = None
    quick_ratio: float | None = None
    pe_ttm: float | None = None
    ev_ebitda: float | None = None
    ps_ttm: float | None = None
    pb: float | None = None
    fcf_yield: float | None = None
    div_yield: float | None = None
    momentum_pct: float | None = None
    low_vol_pct: float | None = None
    size_pct: float | None = None
    value_pct: float | None = None
    quality_pct: float | None = None
    growth_pct: float | None = None
    cerno_score: float | None = None
    sentiment_score: float | None = None
    buzz_z: float | None = None
    surprise_z: float | None = None


class CoverageOut(BaseModel):
    with_full_data: int
    total: int


class ScreenRunRequest(BaseModel):
    query: str = ""
    chips: list[dict[str, Any]] = []
    universe: str = Universe.ALL
    sort_by: str = "cerno_score"
    sort_desc: bool = True
    limit: int = 500
    offset: int = 0


class ScreenerRunOut(BaseModel):
    rows: list[ScreenRowOut]
    total: int
    query: str
    universe: str
    coverage: CoverageOut


class PresetOut(BaseModel):
    id: str
    name: str
    description: str
    query: str
    universe: str


class PresetsOut(BaseModel):
    presets: list[PresetOut]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _row_to_out(r: ScreenRow) -> ScreenRowOut:
    return ScreenRowOut(
        ticker=r.ticker,
        name=r.name,
        sector=r.sector,
        industry=r.industry,
        price=r.price,
        pct_chg_1d=r.pct_chg_1d,
        pct_chg_1w=r.pct_chg_1w,
        pct_chg_1m=r.pct_chg_1m,
        pct_chg_3m=r.pct_chg_3m,
        pct_chg_ytd=r.pct_chg_ytd,
        pct_chg_1y=r.pct_chg_1y,
        volume=r.volume,
        avg_vol_20d=r.avg_vol_20d,
        volume_ratio=r.volume_ratio,
        mkt_cap=r.mkt_cap,
        rsi_14=r.rsi_14,
        beta=r.beta,
        revenue_ttm=r.revenue_ttm,
        gross_margin=r.gross_margin,
        operating_margin=r.operating_margin,
        net_margin=r.net_margin,
        roe=r.roe,
        roa=r.roa,
        debt_equity=r.debt_equity,
        quick_ratio=r.quick_ratio,
        pe_ttm=r.pe_ttm,
        ev_ebitda=r.ev_ebitda,
        ps_ttm=r.ps_ttm,
        pb=r.pb,
        fcf_yield=r.fcf_yield,
        div_yield=r.div_yield,
        momentum_pct=r.momentum_pct,
        low_vol_pct=r.low_vol_pct,
        size_pct=r.size_pct,
        value_pct=r.value_pct,
        quality_pct=r.quality_pct,
        growth_pct=r.growth_pct,
        cerno_score=r.cerno_score,
        sentiment_score=r.sentiment_score,
        buzz_z=r.buzz_z,
        surprise_z=r.surprise_z,
    )


def _resolve_chips(req: ScreenRunRequest) -> list[FilterChip]:
    """Prefer chips list; fall back to parsing query string."""
    if req.chips:
        result: list[FilterChip] = []
        for c in req.chips:
            try:
                field = str(c["field"])
                op = str(c["op"])
                value = float(c["value"])
            except (KeyError, TypeError, ValueError):
                continue
            # Validate field against the allow-list to prevent SQL injection
            if field not in FIELDS or op not in ("=", "!=", "<", ">", "<=", ">="):
                continue
            result.append(FilterChip(field=field, op=op, value=value))
        return result
    return parse_query(req.query)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get(
    "/screener/fields",
    response_model=Envelope[FieldsOut],
    operation_id="getScreenerFields",
)
async def get_screener_fields() -> Envelope[FieldsOut]:
    """Return the full field catalog (SC-1)."""
    return Envelope(
        data=FieldsOut(
            fields=[
                FieldMetaOut(
                    id=f.id,
                    label=f.label,
                    description=f.description,
                    category=f.category,
                    unit=f.unit,
                    higher_is=f.higher_is,
                )
                for f in FIELDS.values()
            ]
        ),
        meta=Meta(),
    )


@router.post(
    "/screener/run",
    response_model=Envelope[ScreenerRunOut],
    operation_id="runScreen",
)
async def run_screen_endpoint(
    request: Request,
    body: ScreenRunRequest,
) -> Envelope[ScreenerRunOut]:
    """Run a screen against the cached screen table (SC-2..SC-4)."""
    storage: Storage = request.app.state.storage

    chips = _resolve_chips(body)
    canonical_query = chips_to_query(chips)

    limit = max(1, min(body.limit, 10_000))
    offset = max(0, body.offset)

    rows, total = await asyncio.to_thread(
        run_screen,
        storage.duck,
        chips,
        body.universe,
        body.sort_by,
        body.sort_desc,
        limit,
        offset,
    )

    full_count, total_count = await asyncio.to_thread(screen_coverage, storage.duck)

    return Envelope(
        data=ScreenerRunOut(
            rows=[_row_to_out(r) for r in rows],
            total=total,
            query=canonical_query,
            universe=body.universe,
            coverage=CoverageOut(with_full_data=full_count, total=total_count),
        ),
        meta=Meta(),
    )


@router.get(
    "/screener/presets",
    response_model=Envelope[PresetsOut],
    operation_id="getScreenerPresets",
)
async def get_screener_presets() -> Envelope[PresetsOut]:
    """Return built-in screen presets (SC-5)."""
    return Envelope(
        data=PresetsOut(
            presets=[
                PresetOut(
                    id=p.id,
                    name=p.name,
                    description=p.description,
                    query=p.query,
                    universe=p.universe,
                )
                for p in PRESETS
            ]
        ),
        meta=Meta(),
    )
