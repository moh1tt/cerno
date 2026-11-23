# SPDX-License-Identifier: AGPL-3.0-or-later
"""Quotes, quote feed status and market status (MD-20..24)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.market.calendar import MarketState
from cerno.market.calendar import status as market_status
from cerno.plugin_sdk.capabilities import Capability
from cerno.quotes.service import QuoteMode, QuoteService, QuoteState

router = APIRouter(prefix="/api/v1", tags=["quotes"])
MAX_SYMBOLS = 100


class QuoteOut(BaseModel):
    symbol: str
    last: float
    ts: datetime
    bid: float | None = None
    ask: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    prev_close: float | None = None
    volume: float | None = None
    change: float | None = None
    change_pct: float | None = Field(default=None, description="Fraction: 0.012 = +1.2%.")
    provider: str
    mode: QuoteMode
    badge: str = Field(description='Freshness label, e.g. "Live (IEX)" or "Polling 60s".')
    venue: str | None = None

    @classmethod
    def of(cls, state: QuoteState) -> QuoteOut:
        return cls.model_validate(state.to_json())


@router.get("/quotes", response_model=Envelope[list[QuoteOut]], operation_id="getQuotes")
async def get_quotes(
    request: Request,
    symbols: Annotated[str, Query(description="Comma-separated, e.g. AAPL,MSFT.")],
) -> Envelope[list[QuoteOut]]:
    """Last known quotes; symbols not seen yet are fetched now (one batched call)."""
    service: QuoteService = request.app.state.quotes
    wanted = list(dict.fromkeys(s.strip().upper() for s in symbols.split(",") if s.strip()))
    if not wanted or len(wanted) > MAX_SYMBOLS:
        raise HTTPException(422, f"Ask for 1 to {MAX_SYMBOLS} symbols")
    missing = [s for s in wanted if s not in service.cache]
    if missing:
        await service.snapshot(missing)
    found = [service.cache[s] for s in wanted if s in service.cache]
    caps = [Capability.QUOTES_SNAPSHOT, Capability.QUOTES_STREAM]
    return Envelope(
        data=[QuoteOut.of(q) for q in found],
        meta=Meta(
            provider=found[0].provider if found else None,
            fetched_at=max((q.ts for q in found), default=None),
            # Either capability is enough: missing only when neither is configured.
            missing_capabilities=(
                [c.value for c in caps] if len(service.layer.router.missing(caps)) == 2 else []
            ),
        ),
    )


class FeedStatusOut(BaseModel):
    mode: QuoteMode | None = Field(description="None: no quotes are being followed.")
    provider: str | None = Field(description="Streaming provider.")
    streamed: int
    polled: int
    poll_provider: str | None
    poll_seconds: int | None
    error: str | None = Field(description="Last stream error, if the stream is down.")


@router.get("/quotes/status", response_model=Envelope[FeedStatusOut], operation_id="getQuoteFeed")
async def get_feed(request: Request) -> Envelope[FeedStatusOut]:
    service: QuoteService = request.app.state.quotes
    s = service.status
    return Envelope(
        data=FeedStatusOut(
            mode=s.mode, provider=s.provider, streamed=len(s.streamed), polled=len(s.polled),
            poll_provider=s.poll_provider, poll_seconds=s.poll_seconds, error=s.error,
        ),
        meta=Meta(provider=s.provider or s.poll_provider),
    )  # fmt: skip


class MarketStatusOut(BaseModel):
    state: MarketState
    session: date = Field(description="Today if it trades, else the next trading day.")
    opens_at: datetime
    closes_at: datetime
    early_close: bool
    holiday: str | None
    next_change: datetime


@router.get(
    "/market/status", response_model=Envelope[MarketStatusOut], operation_id="getMarketStatus"
)
async def get_market_status() -> Envelope[MarketStatusOut]:
    """NYSE session state from the built-in calendar (MD-24)."""
    s = market_status(datetime.now(UTC))
    return Envelope(
        data=MarketStatusOut(
            state=s.state, session=s.session, opens_at=s.opens_at, closes_at=s.closes_at,
            early_close=s.early_close, holiday=s.holiday, next_change=s.next_change,
        ),
        meta=Meta(),
    )  # fmt: skip
