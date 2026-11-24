# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ownership tab (P1-07c; EQ-71): insider transactions, monthly net open-market buying and
cluster buys, point in time. Institutional holders (EQ-70) arrive with the opt-in SEC 13F
job; until then `meta.missing_capabilities` reports `ownership.institutions`."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.errors import NotFoundError
from cerno.plugin_sdk.schemas import InsiderTransaction, SymbolRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.quant import insiders as q
from cerno.securities.resolve import resolve

router = APIRouter(prefix="/api/v1", tags=["ownership"])

NEEDS = [Capability.OWNERSHIP_INSIDERS, Capability.OWNERSHIP_INSTITUTIONS]
MONTHS = 12


class InsiderOut(BaseModel):
    insider_name: str
    title: str | None
    transaction_date: date
    code: str = Field(description="Form 4 transaction code.")
    code_label: str
    side: q.Side = Field(description="buy (P), sell (S) or other (not counted as a signal).")
    shares: float = Field(description="Signed: negative when shares were disposed of.")
    price: float | None
    value: float | None = Field(description="|shares| × price.")
    shares_after: float | None
    filed_at: datetime | None
    accession: str | None


class MonthOut(BaseModel):
    month: date
    bought: float
    sold: float
    net: float


class ClusterOut(BaseModel):
    start: date
    end: date
    insiders: list[str]


class InsidersOut(BaseModel):
    symbol: str
    as_of: datetime
    transactions: list[InsiderOut] = Field(description="Newest trade first.")
    covered_from: date | None = Field(
        description="Oldest trade returned; the provider may cover less than 12 months."
    )
    monthly: list[MonthOut] = Field(description="Last 12 calendar months, oldest first.")
    net_value_12m: float = Field(description="Metric `insider_net_value` over 12 months.")
    clusters: list[ClusterOut] = Field(description="Metric `insider_cluster_buy`, oldest first.")


def _cutoff(as_of: date | None) -> datetime:
    now = datetime.now(UTC)
    if as_of is None:
        return now
    return min(now, datetime.combine(as_of, time(23, 59, 59), NEW_YORK).astimezone(UTC))


def _out(t: InsiderTransaction) -> InsiderOut:
    return InsiderOut(
        insider_name=t.insider_name,
        title=t.title,
        transaction_date=t.transaction_date,
        code=t.code,
        code_label=q.CODE_LABELS.get(t.code, t.code),
        side=q.side(t.code),
        shares=t.shares,
        price=t.price,
        value=q.value(t),
        shares_after=t.shares_after,
        filed_at=t.filed_at,
        accession=t.accession,
    )


@router.get(
    "/ownership/{symbol}/insiders",
    response_model=Envelope[InsidersOut],
    operation_id="getInsiders",
)
async def get_insiders(
    request: Request,
    symbol: str,
    as_of: Annotated[
        date | None, Query(description="Only Form 4s public by the end of this day (ET).")
    ] = None,
) -> Envelope[InsidersOut]:
    """Insider transactions with monthly net open-market buying and cluster buys (EQ-71)."""
    layer: ProviderLayer = request.app.state.providers
    found = await resolve(layer, request.app.state.storage.duck, symbol, datetime.now(UTC))
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    cutoff = _cutoff(as_of)
    meta = Meta(missing_capabilities=layer.router.missing(NEEDS))
    rows: list[InsiderTransaction] = []
    try:
        routed = await layer.router.call(
            Capability.OWNERSHIP_INSIDERS, SymbolRequest(symbol=found.ticker)
        )
        rows = list(routed.data)
        meta = Meta(**routed.meta(), missing_capabilities=meta.missing_capabilities)
    except (MissingCapabilityError, NotFoundError):
        pass
    except AllProvidersFailedError as exc:
        raise HTTPException(503, "No insider-data provider is answering right now") from exc

    def compute() -> InsidersOut:
        shown = q.known(rows, cutoff)
        end = cutoff.astimezone(NEW_YORK).date()
        start = end - timedelta(days=365)
        return InsidersOut(
            symbol=found.ticker,
            as_of=cutoff,
            transactions=[_out(t) for t in shown],
            covered_from=min((t.transaction_date for t in shown), default=None),
            monthly=[
                MonthOut(month=m.month, bought=m.bought, sold=m.sold, net=m.net)
                for m in q.monthly(shown, end, MONTHS)
            ],
            net_value_12m=q.net_value(shown, start, end),
            clusters=[
                ClusterOut(start=c.start, end=c.end, insiders=list(c.insiders))
                for c in q.clusters(shown)
            ],
        )

    return Envelope(data=await asyncio.to_thread(compute), meta=meta)
