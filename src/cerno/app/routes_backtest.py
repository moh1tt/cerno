# SPDX-License-Identifier: AGPL-3.0-or-later
"""Backtester endpoints (P3-04)."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import date

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1/backtest", tags=["backtest"])

# All available factors (sub-metrics + composites).
# IDs must match what factors.compute_factors() writes to factor_score.factor.
_ALL_FACTORS: list[dict[str, str]] = [
    # Composites (most data available — shown first)
    {"id": "cerno_score",      "label": "Cerno Score",          "group": "Composite"},
    {"id": "momentum",         "label": "Momentum Composite",   "group": "Composite"},
    {"id": "low_vol",          "label": "Low Vol Composite",    "group": "Composite"},
    {"id": "size",             "label": "Size Composite",       "group": "Composite"},
    {"id": "value",            "label": "Value Composite",      "group": "Composite"},
    {"id": "quality",          "label": "Quality Composite",    "group": "Composite"},
    {"id": "growth",           "label": "Growth Composite",     "group": "Composite"},
    # Sub-metrics
    {"id": "value_ey",         "label": "Earnings Yield",       "group": "Value"},
    {"id": "value_fcf_yield",  "label": "FCF Yield",            "group": "Value"},
    {"id": "value_bp",         "label": "Book-to-Price",        "group": "Value"},
    {"id": "value_sales_ev",   "label": "Sales/EV",             "group": "Value"},
    {"id": "quality_gp_assets","label": "Gross Profitability",  "group": "Quality"},
    {"id": "quality_accruals", "label": "Accruals (-)",         "group": "Quality"},
    {"id": "quality_leverage", "label": "Leverage (-)",         "group": "Quality"},
    {"id": "growth_rev_yoy",   "label": "Revenue Growth YoY",  "group": "Growth"},
    {"id": "growth_eps_yoy",   "label": "EPS Growth YoY",      "group": "Growth"},
    {"id": "size_mkt_cap",     "label": "Size (Mkt Cap)",       "group": "Size"},
    {"id": "low_vol_rvol",     "label": "Low Volatility (RVol)","group": "Low Vol"},
    {"id": "low_vol_beta",     "label": "Low Beta",             "group": "Low Vol"},
    {"id": "momentum_12_1",    "label": "12-1M Momentum",       "group": "Momentum"},
    {"id": "momentum_6_1",     "label": "6-1M Momentum",        "group": "Momentum"},
    {"id": "momentum_hi52w",   "label": "52W High Proximity",   "group": "Momentum"},
]


# ---------------------------------------------------------------------------
# Output schemas
# ---------------------------------------------------------------------------


class FactorInfo(BaseModel):
    id: str
    label: str
    group: str


class ICPointOut(BaseModel):
    date: str
    ic: float


class ICHorizonOut(BaseModel):
    horizon: int
    series: list[ICPointOut]
    mean_ic: float
    std_ic: float
    ic_ir: float
    t_stat: float
    n_obs: int


class ICOut(BaseModel):
    factor: str
    horizons: list[ICHorizonOut]


class QuantilePointOut(BaseModel):
    date: str
    returns: dict[str, float]   # quantile as string key
    spread: float
    cumulative: dict[str, float]


class QuantileStatsOut(BaseModel):
    quantile: int
    cagr: float
    sharpe: float
    max_drawdown: float
    annualised_vol: float
    n_obs: int


class TurnoverPointOut(BaseModel):
    rebalance_date: str
    turnover: float
    cost_bps: float


class QuantileOut(BaseModel):
    factor: str
    series: list[QuantilePointOut]
    stats: list[QuantileStatsOut]
    turnover: list[TurnoverPointOut]
    spread_sharpe: float
    n_securities: int


class BacktestOut(BaseModel):
    ic: ICOut
    quantiles: QuantileOut
    missing_capabilities: list[str]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/factors")
async def list_factors(
    request: Request,
) -> Envelope[list[FactorInfo]]:
    """List all available factors for backtesting."""
    return Envelope(
        data=[FactorInfo(**f) for f in _ALL_FACTORS],
        meta=Meta(missing_capabilities=[]),
    )


@router.get("/run")
async def run_backtest(
    request: Request,
    factor: str = Query(..., description="Factor ID from /backtest/factors"),
    start_date: str | None = Query(None, description="YYYY-MM-DD"),
    end_date: str | None = Query(None, description="YYYY-MM-DD"),
    horizons: str = Query("5,21,63", description="Comma-separated horizon days"),
    cost_bps: float = Query(10.0, description="One-way transaction cost in bps"),
) -> Envelope[BacktestOut]:
    """Run IC analysis and quantile portfolio backtest for a factor."""
    storage: Storage = request.app.state.storage

    # Parse dates
    parsed_start: date | None = None
    parsed_end: date | None = None
    if start_date:
        with contextlib.suppress(ValueError):
            parsed_start = date.fromisoformat(start_date)
    if end_date:
        with contextlib.suppress(ValueError):
            parsed_end = date.fromisoformat(end_date)

    # Parse horizons
    h_list = [5, 21, 63]
    with contextlib.suppress(ValueError):
        h_list = [int(h.strip()) for h in horizons.split(",") if h.strip()]

    missing: list[str] = []

    # Check if factor_score data exists
    with storage.duck.cursor() as cur:
        row = cur.execute(
            "SELECT COUNT(*) FROM factor_score WHERE factor = ?", [factor]
        ).fetchone()
        has_data = bool(row and row[0] and row[0] > 0)

    if not has_data:
        missing.append(f"factor_score:{factor}")
        # Return empty result
        empty_ic = ICOut(factor=factor, horizons=[
            ICHorizonOut(horizon=h, series=[], mean_ic=0.0, std_ic=0.0,
                         ic_ir=0.0, t_stat=0.0, n_obs=0)
            for h in h_list
        ])
        empty_q = QuantileOut(
            factor=factor, series=[], stats=[], turnover=[],
            spread_sharpe=0.0, n_securities=0,
        )
        return Envelope(
            data=BacktestOut(ic=empty_ic, quantiles=empty_q, missing_capabilities=missing),
            meta=Meta(missing_capabilities=missing),
        )

    from cerno.backtest.ic import compute_ic
    from cerno.backtest.quantile import compute_quantiles

    ic_result, q_result = await asyncio.gather(
        asyncio.to_thread(compute_ic, storage.duck, factor, h_list, parsed_start, parsed_end),
        asyncio.to_thread(
            compute_quantiles, storage.duck, factor, 5, parsed_start, parsed_end, cost_bps
        ),
    )

    ic_out = ICOut(
        factor=ic_result.factor,
        horizons=[
            ICHorizonOut(
                horizon=h.horizon,
                series=[ICPointOut(date=p.date, ic=p.ic) for p in h.series],
                mean_ic=h.mean_ic,
                std_ic=h.std_ic,
                ic_ir=h.ic_ir,
                t_stat=h.t_stat,
                n_obs=h.n_obs,
            )
            for h in ic_result.horizons
        ],
    )

    q_out = QuantileOut(
        factor=q_result.factor,
        series=[
            QuantilePointOut(
                date=s.date,
                returns={str(k): v for k, v in s.returns.items()},
                spread=s.spread,
                cumulative={str(k): v for k, v in s.cumulative.items()},
            )
            for s in q_result.series
        ],
        stats=[
            QuantileStatsOut(
                quantile=st.quantile,
                cagr=st.cagr,
                sharpe=st.sharpe,
                max_drawdown=st.max_drawdown,
                annualised_vol=st.annualised_vol,
                n_obs=st.n_obs,
            )
            for st in q_result.stats
        ],
        turnover=[
            TurnoverPointOut(
                rebalance_date=t.rebalance_date,
                turnover=t.turnover,
                cost_bps=t.cost_bps,
            )
            for t in q_result.turnover
        ],
        spread_sharpe=q_result.spread_sharpe,
        n_securities=q_result.n_securities,
    )

    return Envelope(
        data=BacktestOut(ic=ic_out, quantiles=q_out, missing_capabilities=missing),
        meta=Meta(missing_capabilities=missing),
    )
