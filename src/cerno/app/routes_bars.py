# SPDX-License-Identifier: AGPL-3.0-or-later
"""Daily, weekly and monthly bars with adjustments and market cap (MD-30..33, MD-44)."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.bars.store import Timeframe, last_close, read_daily, state
from cerno.jobs.bars import Listing, fetch_recent
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import Adjustment
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.storage import Storage
from cerno.storage.duck import DuckDB

router = APIRouter(prefix="/api/v1", tags=["bars"])
DEFAULT_SPAN = timedelta(days=366)


class BarPoint(BaseModel):
    t: date = Field(description="Session date (weekly/monthly: the period's first session).")
    o: float
    h: float
    l: float  # noqa: E741 - OHLC convention
    c: float
    v: float
    market_cap: float | None = Field(
        default=None, description="Raw close x shares outstanding known that day (issuer total)."
    )


class BarSeries(BaseModel):
    symbol: str
    security_id: str
    tf: Timeframe
    adjust: Adjustment
    start: date
    end: date
    bars: list[BarPoint] = Field(description="Oldest first.")
    history_from: date | None = Field(description="Oldest stored session.")
    history_complete: bool = Field(description="Backfill reached the provider's first bar.")
    adjusted_by_actions: bool = Field(
        description="Splits/dividends are known (else split/total equal raw)."
    )


def _listing(duck: DuckDB, symbol: str) -> tuple[Listing, str | None] | None:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT id, ticker, issuer_id FROM security WHERE ticker = ? "
            "ORDER BY active DESC LIMIT 1",
            [symbol.strip().upper()],
        ).fetchone()
    return (Listing(str(row[0]), str(row[1])), row[2]) if row else None


@router.get("/bars/{symbol}", response_model=Envelope[BarSeries], operation_id="getBars")
async def get_bars(
    request: Request,
    symbol: str,
    tf: Timeframe = Timeframe.DAY,
    adjust: Adjustment = Adjustment.SPLIT,
    start: Annotated[
        date | None, Query(alias="from", description="Default: one year before `to`.")
    ] = None,
    end: Annotated[date | None, Query(alias="to", description="Default: the last close.")] = None,
) -> Envelope[BarSeries]:
    """Price history; the missing recent range is fetched first (one call)."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    found = await asyncio.to_thread(_listing, storage.duck, symbol)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    listing, issuer_id = found
    now = datetime.now(UTC)
    # Answer from what's stored when no provider can help; meta says what's missing.
    with contextlib.suppress(MissingCapabilityError, AllProvidersFailedError):
        await fetch_recent(layer, storage.duck, listing, now)
    end = end or last_close(now)
    start = start or end - DEFAULT_SPAN
    if start > end:
        raise HTTPException(422, "`from` is after `to`")
    rows = await asyncio.to_thread(
        read_daily, storage.duck, listing.security_id, issuer_id, start, end, adjust, tf
    )
    current = await asyncio.to_thread(state, storage.duck, listing.security_id)
    needs = [Capability.BARS_DAILY]
    if adjust is not Adjustment.RAW and current.provider != "demo":  # demo has no actions
        needs.append(Capability.CORPORATE_SPLITS)
        if adjust is Adjustment.TOTAL:
            needs.append(Capability.CORPORATE_DIVIDENDS)
    return Envelope(
        data=BarSeries(
            symbol=listing.ticker, security_id=listing.security_id, tf=tf, adjust=adjust,
            start=start, end=end,
            bars=[
                BarPoint(t=r.day, o=r.open, h=r.high, l=r.low, c=r.close, v=r.volume,
                         market_cap=r.market_cap)
                for r in rows
            ],
            history_from=current.first, history_complete=current.complete,
            adjusted_by_actions=current.actions_at is not None,
        ),
        meta=Meta(
            provider=current.provider, fetched_at=current.fetched_at,
            missing_capabilities=layer.router.missing(needs),
        ),
    )  # fmt: skip
