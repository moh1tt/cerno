# SPDX-License-Identifier: AGPL-3.0-or-later
"""Security search for ⌘K (P1-05; M1 §4 `GET /api/v1/securities/search`)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk.capabilities import Capability
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.search.index import Hit, Match
from cerno.search.service import SearchService

router = APIRouter(prefix="/api/v1", tags=["securities"])

MATCH: dict[Match, Literal["ticker", "alias", "name"]] = {
    Match.TICKER: "ticker",
    Match.ALIAS: "alias",
}


def _kind(hit: Hit) -> Literal["ticker", "alias", "name"]:
    if hit.match is Match.PREFIX and hit.sub == 0:
        return "ticker"  # the ticker starts with the query
    return MATCH.get(hit.match, "name")


class SearchHitOut(BaseModel):
    symbol: str
    name: str
    exchange: str | None = None
    type: str | None = Field(default=None, description='"common", "etf", "adr", …')
    active: bool = Field(default=True, description="False for delisted listings.")
    match: Literal["ticker", "alias", "name"] = Field(
        description="What matched: the ticker, an alias (brand or former ticker), or the name."
    )
    note: str | None = Field(
        default=None, description='Why an alias matched, e.g. "formerly FB" or "Google".'
    )

    @classmethod
    def of(cls, hit: Hit) -> SearchHitOut:
        e = hit.entry
        return cls(
            symbol=e.symbol, name=e.name, exchange=e.exchange, type=e.type, active=e.active,
            match=_kind(hit), note=hit.note,
        )  # fmt: skip


@router.get(
    "/securities/search",
    response_model=Envelope[list[SearchHitOut]],
    operation_id="searchSecurities",
)
async def search_securities(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=100, description="Ticker or name.")],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> Envelope[list[SearchHitOut]]:
    """Tickers, company names, brand names and former tickers, best match first."""
    service: SearchService = request.app.state.search
    try:
        hits, provider = await service.search(q, limit)
    except MissingCapabilityError:
        return Envelope(
            data=[], meta=Meta(missing_capabilities=[Capability.REFERENCE_SEARCH.value])
        )
    except AllProvidersFailedError:
        hits, provider = [], None
    return Envelope(data=[SearchHitOut.of(h) for h in hits], meta=Meta(provider=provider))
