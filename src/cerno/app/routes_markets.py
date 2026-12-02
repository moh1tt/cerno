# SPDX-License-Identifier: AGPL-3.0-or-later
"""Markets, Sectors, Breadth, Factor Monitor and Macro endpoints (P2-04, SM-1..SM-42)."""

from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import MacroObservation, MacroRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import MissingCapabilityError
from cerno.quant.market import (
    BreadthData,
    FactorReturnSeries,
    HeatmapTile,
    MoverRow,
    RRGSector,
    SectorPerfRow,
    heatmap_tiles,
    latest_breadth,
    latest_factor_returns,
    rrg_data,
    sector_perf_matrix,
    top_movers,
)
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["markets"])

# ---------------------------------------------------------------------------
# Output schemas
# ---------------------------------------------------------------------------


class HeatmapTileOut(BaseModel):
    ticker: str
    name: str
    sector: str | None = None
    industry: str | None = None
    price: float | None = None
    pct_chg: float | None = None
    mkt_cap: float | None = None


class HeatmapOut(BaseModel):
    period: str
    tiles: list[HeatmapTileOut]


class MoverOut(BaseModel):
    ticker: str
    name: str
    sector: str | None = None
    price: float | None = None
    pct_chg: float | None = None
    volume: float | None = None
    volume_ratio: float | None = None


class MoversOut(BaseModel):
    kind: str
    movers: list[MoverOut]


class SectorPerfOut(BaseModel):
    sector_id: str
    sector_name: str
    ret_1d: float | None = None
    ret_1w: float | None = None
    ret_1m: float | None = None
    ret_3m: float | None = None
    ret_ytd: float | None = None
    ret_1y: float | None = None


class RRGPointOut(BaseModel):
    week: date
    rs_ratio: float
    rs_momentum: float


class RRGSectorOut(BaseModel):
    sector_id: str
    sector_name: str
    tail: list[RRGPointOut]


class RRGOut(BaseModel):
    sectors: list[RRGSectorOut]


class BreadthOut(BaseModel):
    as_of: date | None = None
    pct_above_50: float | None = None
    pct_above_200: float | None = None
    advances: int | None = None
    declines: int | None = None
    unchanged: int | None = None
    ad_line: float | None = None
    mcclellan_osc: float | None = None


class FactorReturnSeriesOut(BaseModel):
    factor: str
    dates: list[date]
    ls_returns: list[float | None]
    long_returns: list[float | None]
    short_returns: list[float | None]


class FactorMonitorOut(BaseModel):
    series: list[FactorReturnSeriesOut]


class MacroSeriesOut(BaseModel):
    series_id: str
    observations: list[MacroObservation]


_DASHBOARD_SERIES = {
    "DGS3MO": "3M yield",
    "DGS2": "2Y yield",
    "DGS5": "5Y yield",
    "DGS10": "10Y yield",
    "DGS30": "30Y yield",
    "T10Y2Y": "10Y-2Y spread",
    "T10Y3M": "10Y-3M spread",
    "CPIAUCSL": "CPI (YoY)",
    "UNRATE": "Unemployment",
    "ICSA": "Initial claims",
    "BAMLH0A0HYM2": "HY OAS",
    "BAMLC0A0CM": "IG OAS",
    "DCOILWTICO": "WTI crude",
    "DTWEXBGS": "USD index",
}


class MacroDashboardSeriesOut(BaseModel):
    series_id: str
    label: str
    observations: list[MacroObservation]


class MacroDashboardOut(BaseModel):
    series: list[MacroDashboardSeriesOut]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

NEEDS_BARS = [Capability.BARS_DAILY]
NEEDS_MACRO = [Capability.MACRO_SERIES]


def _tile_out(t: HeatmapTile) -> HeatmapTileOut:
    return HeatmapTileOut(
        ticker=t.ticker,
        name=t.name,
        sector=t.sector,
        industry=t.industry,
        price=t.price,
        pct_chg=t.pct_chg,
        mkt_cap=t.mkt_cap,
    )


def _mover_out(m: MoverRow) -> MoverOut:
    vol_ratio = (m.volume / m.adv) if m.volume and m.adv and m.adv > 0 else None
    return MoverOut(
        ticker=m.ticker,
        name=m.name,
        sector=m.sector,
        price=m.price,
        pct_chg=m.pct_chg,
        volume=m.volume,
        volume_ratio=vol_ratio,
    )


def _sector_perf_out(s: SectorPerfRow) -> SectorPerfOut:
    return SectorPerfOut(
        sector_id=s.sector_id,
        sector_name=s.sector_name,
        ret_1d=s.ret_1d,
        ret_1w=s.ret_1w,
        ret_1m=s.ret_1m,
        ret_3m=s.ret_3m,
        ret_ytd=s.ret_ytd,
        ret_1y=s.ret_1y,
    )


def _rrg_sector_out(s: RRGSector) -> RRGSectorOut:
    return RRGSectorOut(
        sector_id=s.sector_id,
        sector_name=s.sector_name,
        tail=[
            RRGPointOut(week=p.week, rs_ratio=p.rs_ratio, rs_momentum=p.rs_momentum) for p in s.tail
        ],
    )


def _factor_series_out(s: FactorReturnSeries) -> FactorReturnSeriesOut:
    return FactorReturnSeriesOut(
        factor=s.factor,
        dates=s.dates,
        ls_returns=s.ls_returns,
        long_returns=s.long_returns,
        short_returns=s.short_returns,
    )


def _breadth_out(b: BreadthData) -> BreadthOut:
    return BreadthOut(
        as_of=b.as_of,
        pct_above_50=b.pct_above_50,
        pct_above_200=b.pct_above_200,
        advances=b.advances,
        declines=b.declines,
        ad_line=b.ad_line,
        mcclellan_osc=b.mcclellan_osc,
    )


# ---------------------------------------------------------------------------
# Routes — markets
# ---------------------------------------------------------------------------


@router.get(
    "/markets/heatmap",
    response_model=Envelope[HeatmapOut],
    operation_id="getMarketsHeatmap",
)
async def get_markets_heatmap(
    request: Request,
    period: str = Query("1d", pattern="^(1d|1w|1m|3m|ytd|1y)$"),
) -> Envelope[HeatmapOut]:
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    tiles = await asyncio.to_thread(heatmap_tiles, storage.duck, period)
    return Envelope(
        data=HeatmapOut(period=period, tiles=[_tile_out(t) for t in tiles]),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS_BARS)),
    )


@router.get(
    "/markets/movers",
    response_model=Envelope[MoversOut],
    operation_id="getMarketsMovers",
)
async def get_markets_movers(
    request: Request,
    kind: str = Query("gainers", pattern="^(gainers|losers|active)$"),
    limit: int = Query(20, ge=1, le=50),
) -> Envelope[MoversOut]:
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    movers = await asyncio.to_thread(top_movers, storage.duck, kind, limit)
    return Envelope(
        data=MoversOut(kind=kind, movers=[_mover_out(m) for m in movers]),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS_BARS)),
    )


@router.get(
    "/markets/breadth",
    response_model=Envelope[BreadthOut],
    operation_id="getMarketsBreadth",
)
async def get_markets_breadth(
    request: Request,
) -> Envelope[BreadthOut]:
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    breadth = await asyncio.to_thread(latest_breadth, storage.duck)
    return Envelope(
        data=_breadth_out(breadth),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS_BARS)),
    )


# ---------------------------------------------------------------------------
# Routes — sectors
# ---------------------------------------------------------------------------


@router.get(
    "/sectors/performance",
    response_model=Envelope[list[SectorPerfOut]],
    operation_id="getSectorsPerformance",
)
async def get_sectors_performance(
    request: Request,
) -> Envelope[list[SectorPerfOut]]:
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    rows = await asyncio.to_thread(sector_perf_matrix, storage.duck)
    return Envelope(
        data=[_sector_perf_out(r) for r in rows],
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS_BARS)),
    )


@router.get(
    "/sectors/rrg",
    response_model=Envelope[RRGOut],
    operation_id="getSectorsRRG",
)
async def get_sectors_rrg(
    request: Request,
) -> Envelope[RRGOut]:
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    sectors = await asyncio.to_thread(rrg_data, storage.duck)
    return Envelope(
        data=RRGOut(sectors=[_rrg_sector_out(s) for s in sectors]),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS_BARS)),
    )


# ---------------------------------------------------------------------------
# Routes — factor monitor
# ---------------------------------------------------------------------------


@router.get(
    "/markets/factor-monitor",
    response_model=Envelope[FactorMonitorOut],
    operation_id="getFactorMonitor",
)
async def get_factor_monitor(
    request: Request,
    days: int = Query(252, ge=1, le=1260),
) -> Envelope[FactorMonitorOut]:
    storage: Storage = request.app.state.storage
    series = await asyncio.to_thread(latest_factor_returns, storage.duck, days)
    return Envelope(
        data=FactorMonitorOut(series=[_factor_series_out(s) for s in series]),
        meta=Meta(),
    )


# ---------------------------------------------------------------------------
# Routes — macro (FRED)
# ---------------------------------------------------------------------------


@router.get(
    "/macro/series/{series_id}",
    response_model=Envelope[MacroSeriesOut],
    operation_id="getMacroSeries",
)
async def get_macro_series(
    request: Request,
    series_id: str,
    start: date | None = None,
    end: date | None = None,
) -> Envelope[MacroSeriesOut]:
    layer: ProviderLayer = request.app.state.providers
    missing = layer.router.missing(NEEDS_MACRO)
    if missing:
        return Envelope(
            data=MacroSeriesOut(series_id=series_id, observations=[]),
            meta=Meta(missing_capabilities=missing),
        )
    try:
        result = await layer.router.call(
            Capability.MACRO_SERIES,
            MacroRequest(series_id=series_id, start=start, end=end),
        )
        return Envelope(
            data=MacroSeriesOut(series_id=series_id, observations=result.data),
            meta=Meta(),
        )
    except MissingCapabilityError:
        return Envelope(
            data=MacroSeriesOut(series_id=series_id, observations=[]),
            meta=Meta(missing_capabilities=[Capability.MACRO_SERIES.value]),
        )


@router.get(
    "/macro/dashboard",
    response_model=Envelope[MacroDashboardOut],
    operation_id="getMacroDashboard",
)
async def get_macro_dashboard(
    request: Request,
) -> Envelope[MacroDashboardOut]:
    layer: ProviderLayer = request.app.state.providers
    missing = layer.router.missing(NEEDS_MACRO)
    if missing:
        return Envelope(
            data=MacroDashboardOut(series=[]),
            meta=Meta(missing_capabilities=missing),
        )

    async def _fetch(sid: str, label: str) -> MacroDashboardSeriesOut | None:
        try:
            result = await layer.router.call(
                Capability.MACRO_SERIES,
                MacroRequest(series_id=sid),
            )
            return MacroDashboardSeriesOut(
                series_id=sid, label=label, observations=result.data[-365:]
            )
        except (MissingCapabilityError, Exception):
            return None

    results = await asyncio.gather(
        *[_fetch(sid, label) for sid, label in _DASHBOARD_SERIES.items()],
        return_exceptions=False,
    )
    series = [r for r in results if r is not None]
    return Envelope(
        data=MacroDashboardOut(series=series),
        meta=Meta(),
    )
