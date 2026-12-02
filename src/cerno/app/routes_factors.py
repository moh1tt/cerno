# SPDX-License-Identifier: AGPL-3.0-or-later
"""Factor score endpoints (P2-03): composite factor scores and sub-metrics per security."""

from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.quant.factors import (
    _COMPOSITE_SUBS,
    CERNO_SCORE,
    FACTOR_GROWTH,
    FACTOR_LOW_VOL,
    FACTOR_MOMENTUM,
    FACTOR_QUALITY,
    FACTOR_SIZE,
    FACTOR_VALUE,
    FactorScore,
    latest_scores,
)
from cerno.quant.registry import METRICS
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["factors"])

# --- Output models ---

_COMPOSITE_IDS = [*list(_COMPOSITE_SUBS), "cerno_score"]

_COMPOSITE_META = {
    "momentum": FACTOR_MOMENTUM,
    "low_vol": FACTOR_LOW_VOL,
    "size": FACTOR_SIZE,
    "value": FACTOR_VALUE,
    "quality": FACTOR_QUALITY,
    "growth": FACTOR_GROWTH,
    "cerno_score": CERNO_SCORE,
}


class SubMetricOut(BaseModel):
    id: str
    label: str
    formula: str | None = None
    value: float | None = None
    z: float | None = None
    pct_universe: float | None = None


class FactorOut(BaseModel):
    id: str
    label: str
    description: str
    z: float | None = None
    pct_universe: float | None = None
    sub_metrics: list[SubMetricOut] = []


class FactorPageOut(BaseModel):
    as_of: date | None = None
    cerno_score: float | None = None
    factors: list[FactorOut] = []


def _build_page(as_of: date | None, scores: list[FactorScore]) -> FactorPageOut:
    score_map: dict[str, FactorScore] = {s.factor: s for s in scores}

    cerno = score_map.get("cerno_score")
    cerno_val = cerno.raw if cerno else None

    factors: list[FactorOut] = []
    for factor_id, subs in _COMPOSITE_SUBS.items():
        meta = _COMPOSITE_META.get(factor_id)
        composite = score_map.get(factor_id)
        sub_outs: list[SubMetricOut] = []
        for sub_id in subs:
            m = METRICS.get(sub_id)
            s = score_map.get(sub_id)
            sub_outs.append(
                SubMetricOut(
                    id=sub_id,
                    label=m.label if m else sub_id,
                    formula=m.formula if m else None,
                    value=s.raw if s else None,
                    z=s.z if s else None,
                    pct_universe=s.pct_universe if s else None,
                )
            )
        factors.append(
            FactorOut(
                id=factor_id,
                label=meta.label if meta else factor_id,
                description=meta.formula if meta else "",
                z=composite.z if composite else None,
                pct_universe=composite.pct_universe if composite else None,
                sub_metrics=sub_outs,
            )
        )

    return FactorPageOut(as_of=as_of, cerno_score=cerno_val, factors=factors)


@router.get(
    "/factors/{symbol}",
    response_model=Envelope[FactorPageOut],
    operation_id="getFactors",
)
async def get_factors(
    request: Request,
    symbol: str,
) -> Envelope[FactorPageOut]:
    """Factor scores for a security (P2-03): composites + sub-metrics with cross-sectional
    percentiles.  Returns null scores when insufficient data exists."""
    storage: Storage = request.app.state.storage
    sym = symbol.strip().upper()

    # Resolve symbol → issuer_id
    with storage.duck.cursor() as cur:
        row = cur.execute(
            "SELECT i.id FROM issuer i "
            "JOIN security s ON s.issuer_id = i.id "
            "WHERE s.ticker = ? LIMIT 1",
            [sym],
        ).fetchone()
    if row is None:
        return Envelope(data=FactorPageOut(), meta=Meta())

    issuer_id = str(row[0])
    as_of, scores = await asyncio.to_thread(latest_scores, storage.duck, issuer_id)

    return Envelope(data=_build_page(as_of, scores), meta=Meta())
