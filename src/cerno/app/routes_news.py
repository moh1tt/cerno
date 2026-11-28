# SPDX-License-Identifier: AGPL-3.0-or-later
"""News feed endpoints (P2-01/02, NS-10): stored documents with lexicon sentiment."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.news.store import StoredDocEnriched, recent_for_symbol, recent_for_symbols
from cerno.plugin_sdk.capabilities import Capability
from cerno.providers import ProviderLayer
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["news"])

NEEDS = [Capability.NEWS_HEADLINES]
MAX_SYMBOLS = 50


class NewsItemOut(BaseModel):
    id: str
    type: Literal["news", "rss", "social", "8k"]
    provider: str
    url: str
    title: str
    summary: str | None = None
    published_at: datetime
    ingested_at: datetime
    symbols: list[str]
    # Enrichment fields (NS-2/3; None when not yet enriched)
    sentiment: float | None = None
    event_type: str | None = None
    event_label: str | None = None


class NewsFeedOut(BaseModel):
    items: list[NewsItemOut]
    total: int


def _out(doc: StoredDocEnriched) -> NewsItemOut:
    return NewsItemOut(
        id=doc.id,
        type=doc.type,
        provider=doc.provider,
        url=doc.url,
        title=doc.title,
        summary=doc.summary,
        published_at=doc.published_at,
        ingested_at=doc.ingested_at,
        symbols=doc.symbols,
        sentiment=doc.sentiment,
        event_type=doc.event_type,
        event_label=doc.event_label,
    )


@router.get(
    "/news/{symbol}",
    response_model=Envelope[NewsFeedOut],
    operation_id="getTickerNews",
)
async def get_ticker_news(
    request: Request,
    symbol: str,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    since: Annotated[
        datetime | None,
        Query(description="Only items published after this time (ISO 8601)."),
    ] = None,
) -> Envelope[NewsFeedOut]:
    """News and press releases stored for a symbol, with lexicon sentiment (NS-10)."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    sym = symbol.strip().upper()

    docs = await asyncio.to_thread(
        recent_for_symbol, storage.duck, sym, limit=limit, since=since
    )
    return Envelope(
        data=NewsFeedOut(items=[_out(d) for d in docs], total=len(docs)),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS)),
    )


@router.get(
    "/news",
    response_model=Envelope[NewsFeedOut],
    operation_id="getNewsFeed",
)
async def get_news_feed(
    request: Request,
    symbols: Annotated[
        str | None,
        Query(description="Comma-separated symbols (watchlist); empty = all tracked."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    since: Annotated[
        datetime | None,
        Query(description="Only items published after this time (ISO 8601)."),
    ] = None,
) -> Envelope[NewsFeedOut]:
    """Combined news feed for a set of symbols (watchlist feed, NS-10)."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers

    sym_list = [s.strip().upper() for s in (symbols or "").split(",") if s.strip()][
        :MAX_SYMBOLS
    ]

    docs = await asyncio.to_thread(
        recent_for_symbols, storage.duck, sym_list, limit=limit, since=since
    )
    return Envelope(
        data=NewsFeedOut(items=[_out(d) for d in docs], total=len(docs)),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS)),
    )
