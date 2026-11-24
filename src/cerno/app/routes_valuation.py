# SPDX-License-Identifier: AGPL-3.0-or-later
"""Valuation tab data (P1-07b; EQ-30, EQ-32, EQ-33): multiples history with bands, and the
defaults for the reverse and interactive DCF. The interactive model runs in the browser
(`web/src/ticker/dcf.ts`, mirrored from `cerno.quant.valuation`)."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.routes_securities import ensure_benchmark
from cerno.app.schemas import Envelope, Meta
from cerno.bars.store import state
from cerno.jobs.bars import Listing, backfill_one, fetch_recent
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.errors import NotFoundError
from cerno.plugin_sdk.schemas import MacroObservation, MacroRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.quant import valuation as v
from cerno.securities.resolve import Found, ensure_fundamentals, resolve
from cerno.securities.valuation import LOAD_YEARS, valuation
from cerno.storage import Storage
from cerno.storage.duck import DuckDB

router = APIRouter(prefix="/api/v1", tags=["valuation"])

RISK_FREE_SERIES = "DGS10"
"""FRED: 10-year Treasury constant-maturity yield, percent."""
BACKFILL_CALLS = 3
NEEDS = [
    Capability.BARS_DAILY,
    Capability.FUNDAMENTALS_FACTS_ASREPORTED,
    Capability.MACRO_SERIES,
]


class BandPointOut(BaseModel):
    date: date
    value: float | None
    mean: float | None = Field(description="Rolling 5-year mean (metric `multiple_band`).")
    upper: float | None
    lower: float | None


class MultipleOut(BaseModel):
    id: str = Field(description="Metric registry id.")
    points: list[BandPointOut] = Field(description="Weekly, oldest first, up to 10 years.")
    current: float | None
    percentile_5y: float | None = Field(description="Metric `multiple_percentile`, 5 years.")
    percentile_10y: float | None


class DcfOut(BaseModel):
    revenue: float | None = Field(description="TTM revenue, the model's base year.")
    fcff: float | None = Field(description="TTM free cash flow to the firm (`fcff_ttm`).")
    margin: float | None = Field(description="FCFF / revenue (TTM).")
    growth: float = Field(description="Default revenue growth for years 1-5.")
    growth_source: Literal["history", "default"]
    growth_5y: float | None = Field(description="Historical revenue CAGR (about 5 years).")
    debt: float
    cash: float = Field(description="Cash, equivalents and short-term investments.")
    shares: float | None
    beta: float
    risk_free: float
    risk_free_source: Literal["fred", "default"]
    erp: float
    cost_of_debt: float
    tax_rate: float
    wacc: float
    terminal_growth: float
    implied_growth: float | None = Field(
        description="Reverse DCF (`reverse_dcf_growth`) at the default WACC."
    )


class ValuationOut(BaseModel):
    symbol: str
    as_of: date | None = Field(description="Last close used.")
    price: float | None
    market_cap: float | None
    enterprise_value: float | None
    multiples: list[MultipleOut]
    dcf: DcfOut | None
    history_from: date | None = Field(description="First stored daily bar.")


async def _risk_free(layer: ProviderLayer, day: date) -> tuple[float, Literal["fred", "default"]]:
    """The latest 10-year Treasury yield on or before `day` (decimal), or the default."""
    request = MacroRequest(series_id=RISK_FREE_SERIES, start=day - timedelta(days=14), end=day)
    with contextlib.suppress(MissingCapabilityError, AllProvidersFailedError, NotFoundError):
        routed = await layer.router.call(Capability.MACRO_SERIES, request)
        observations: list[MacroObservation] = routed.data
        values = [o for o in observations if o.value is not None and o.date <= day]
        if values:
            latest = max(values, key=lambda o: o.date)
            assert latest.value is not None
            return latest.value / 100, "fred"
    return v.DEFAULT_RISK_FREE, "default"


async def _history(layer: ProviderLayer, duck: DuckDB, found: Found, now: datetime) -> None:
    """Recent bars, then up to `BACKFILL_CALLS` older chunks until 15 years are stored."""
    listing = Listing(found.security_id, found.ticker)
    with contextlib.suppress(MissingCapabilityError, AllProvidersFailedError):
        await fetch_recent(layer, duck, listing, now)
        target = now.date() - timedelta(days=round(LOAD_YEARS * 365.25))
        for _ in range(BACKFILL_CALLS):
            current = await asyncio.to_thread(state, duck, found.security_id)
            if current.complete or current.first is None or current.first <= target:
                return
            await backfill_one(layer, duck, listing, now, background=False)


@router.get(
    "/valuation/{symbol}", response_model=Envelope[ValuationOut], operation_id="getValuation"
)
async def get_valuation(
    request: Request,
    symbol: str,
    as_of: Annotated[
        date | None, Query(description="Value as known at the end of this day (ET).")
    ] = None,
) -> Envelope[ValuationOut]:
    """Multiples history (EQ-30) and DCF defaults (EQ-32, EQ-33), point in time."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    now = datetime.now(UTC)
    cutoff = (
        min(now, datetime.combine(as_of, time(23, 59, 59), NEW_YORK).astimezone(UTC))
        if as_of
        else now
    )
    found = await resolve(layer, storage.duck, symbol, now)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    day = cutoff.astimezone(NEW_YORK).date()
    (rf, rf_source), _, _, _ = await asyncio.gather(
        _risk_free(layer, day),
        _history(layer, storage.duck, found, now),
        ensure_fundamentals(layer, storage.duck, found, now),
        ensure_benchmark(layer, storage.duck, found, now),
    )
    result = await asyncio.to_thread(valuation, storage.duck, found, cutoff, rf)
    first = (await asyncio.to_thread(state, storage.duck, found.security_id)).first
    d = result.dcf
    return Envelope(
        data=ValuationOut(
            symbol=found.ticker,
            as_of=result.as_of,
            price=result.price,
            market_cap=result.market_cap,
            enterprise_value=result.enterprise_value,
            multiples=[
                MultipleOut(
                    id=m.metric_id,
                    points=[
                        BandPointOut(
                            date=p.day,
                            value=p.value,
                            mean=p.band.mean,
                            upper=p.band.upper,
                            lower=p.band.lower,
                        )
                        for p in m.points
                    ],
                    current=m.current,
                    percentile_5y=m.percentile_5y,
                    percentile_10y=m.percentile_10y,
                )
                for m in result.multiples
            ],
            dcf=DcfOut(
                revenue=d.revenue,
                fcff=d.fcff,
                margin=d.margin,
                growth=d.growth,
                growth_source="history" if d.growth_source == "history" else "default",
                growth_5y=d.growth_5y,
                debt=d.debt,
                cash=d.cash,
                shares=d.shares,
                beta=d.beta,
                risk_free=d.risk_free,
                risk_free_source=rf_source,
                erp=v.ERP,
                cost_of_debt=d.cost_of_debt,
                tax_rate=d.tax_rate,
                wacc=d.wacc,
                terminal_growth=d.terminal_growth,
                implied_growth=d.implied_growth,
            )
            if d
            else None,
            history_from=first,
        ),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS)),
    )
