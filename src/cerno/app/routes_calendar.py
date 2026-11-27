# SPDX-License-Identifier: AGPL-3.0-or-later
"""Earnings calendar (P1-08; WL-3): upcoming reports within a date window."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import DateRangeRequest, EarningsEvent
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError

router = APIRouter(prefix="/api/v1", tags=["calendar"])

NEEDS = [Capability.CALENDAR_EARNINGS]
MAX_SYMBOLS = 200
MAX_WINDOW_DAYS = 90


class EarningsEventOut(BaseModel):
    symbol: str
    report_date: date
    time: Literal["bmo", "amc", "dmh", "unknown"]
    fiscal_period_end: date | None = None
    eps_estimate: float | None = None
    estimated: bool


class EarningsCalendarOut(BaseModel):
    events: list[EarningsEventOut]
    start: date
    end: date


def _out(e: EarningsEvent) -> EarningsEventOut:
    return EarningsEventOut(
        symbol=e.symbol,
        report_date=e.report_date,
        time=e.time,
        fiscal_period_end=e.fiscal_period_end,
        eps_estimate=e.eps_estimate,
        estimated=e.estimated,
    )


@router.get(
    "/calendar/earnings",
    response_model=Envelope[EarningsCalendarOut],
    operation_id="getEarningsCalendar",
)
async def get_earnings_calendar(
    request: Request,
    start: Annotated[date, Query(description="First date of the window (inclusive).")],
    end: Annotated[date, Query(description="Last date of the window (inclusive).")],
    symbols: Annotated[
        str | None,
        Query(description="Comma-separated symbols to filter. Empty = all tracked."),
    ] = None,
) -> Envelope[EarningsCalendarOut]:
    """Earnings reports in a date window, optionally filtered to a symbol list (WL-3)."""
    layer: ProviderLayer = request.app.state.providers
    meta = Meta(missing_capabilities=layer.router.missing(NEEDS))

    sym_list = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()][
        :MAX_SYMBOLS
    ]
    # Clamp window to avoid runaway queries
    effective_end = min(end, date.fromordinal(start.toordinal() + MAX_WINDOW_DAYS))

    events: list[EarningsEvent] = []
    try:
        req = DateRangeRequest(start=start, end=effective_end, symbols=sym_list)
        routed = await layer.router.call(Capability.CALENDAR_EARNINGS, req)
        events = list(routed.data)
        meta = Meta(**routed.meta(), missing_capabilities=meta.missing_capabilities)
    except (MissingCapabilityError, AllProvidersFailedError):
        pass

    # Filter and sort
    if sym_list:
        sym_set = set(sym_list)
        events = [e for e in events if e.symbol in sym_set]
    events.sort(key=lambda e: e.report_date)

    return Envelope(
        data=EarningsCalendarOut(
            events=[_out(e) for e in events],
            start=start,
            end=effective_end,
        ),
        meta=meta,
    )
