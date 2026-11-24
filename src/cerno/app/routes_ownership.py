# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ownership tab (P1-07c): insider transactions, monthly net open-market buying and cluster
buys (EQ-71), and institutional holders from SEC 13F data sets (EQ-70), point in time.

Institutional holders come from the opt-in `sync_13f` job. Until it has loaded a data set,
`meta.missing_capabilities` reports `ownership.institutions`."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.fundamentals.store import shares_history
from cerno.institutions import store as f13
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.errors import NotFoundError
from cerno.plugin_sdk.schemas import InsiderTransaction, SymbolRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.quant import insiders as q
from cerno.quant import institutions as qi
from cerno.securities.resolve import resolve

router = APIRouter(prefix="/api/v1", tags=["ownership"])

NEEDS = [Capability.OWNERSHIP_INSIDERS]
MONTHS = 12
SHARES_WINDOW = timedelta(days=120)
"""Shares outstanding used for a quarter: the cover-page count nearest its end, within this."""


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


# --- institutional holders (EQ-70) ---------------------------------------------------------


class HolderOut(BaseModel):
    filer_cik: str
    filer_name: str
    shares: float
    value_usd: float = Field(description="Market value the manager reported at quarter end.")
    change: float = Field(description="Metric `inst_holder_change`.")
    change_pct: float | None = Field(
        description="Change ÷ previous shares; None when new or unreported."
    )
    status: qi.Status


class QuarterOut(BaseModel):
    period: date
    holders: int
    shares: float
    ownership: float | None = Field(description="Metric `inst_ownership` (fraction).")


class InstitutionsOut(BaseModel):
    symbol: str
    as_of: datetime
    period: date | None = Field(description="Latest complete quarter; None without data.")
    previous_period: date | None
    holders: list[HolderOut] = Field(description=f"Top {qi.TOP} by shares.")
    holder_count: int
    new_count: int = Field(description="Managers reporting a position for the first time.")
    sold_out_count: int = Field(description="Managers that reported one last quarter only.")
    trend: list[QuarterOut] = Field(description="Every loaded complete quarter, oldest first.")
    matched: bool = Field(description="13F CUSIPs are matched to this company's securities.")
    pending_cusips: int = Field(description="CUSIPs still waiting to be matched to tickers.")
    datasets: list[str] = Field(description="Labels of the loaded 13F data sets.")


def _holder(h: qi.Holder) -> HolderOut:
    return HolderOut(
        filer_cik=h.filer_cik,
        filer_name=h.filer_name,
        shares=h.shares,
        value_usd=h.value_usd,
        change=h.change,
        change_pct=h.change_pct,
        status=h.status,
    )


def _nearest_shares(history: list[tuple[date, float]], period: date) -> float | None:
    near = [(abs((d - period).days), v) for d, v in history if abs(d - period) <= SHARES_WINDOW]
    return min(near)[1] if near else None


@router.get(
    "/ownership/{symbol}/institutions",
    response_model=Envelope[InstitutionsOut],
    operation_id="getInstitutions",
)
async def get_institutions(
    request: Request,
    symbol: str,
    as_of: Annotated[
        date | None, Query(description="Only 13F reports filed by the end of this day (ET).")
    ] = None,
) -> Envelope[InstitutionsOut]:
    """Top institutional holders with quarter-over-quarter change and the ownership trend."""
    layer: ProviderLayer = request.app.state.providers
    duck = request.app.state.storage.duck
    found = await resolve(layer, duck, symbol, datetime.now(UTC))
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    cutoff = _cutoff(as_of)

    def compute() -> tuple[InstitutionsOut, datetime | None]:
        loaded = f13.loaded(duck)
        securities = f13.securities(duck, found.issuer_id)
        if loaded and not securities:  # the security may have joined after its CUSIP lookup
            f13.link(duck)
            securities = f13.securities(duck, found.issuer_id)
        quarters = f13.periods(duck, cutoff) if securities else []
        shares = shares_history(duck, found.issuer_id, cutoff) if quarters else []
        by_period = {p: f13.positions(duck, securities, p, cutoff) for p in quarters}
        latest = by_period[quarters[0]] if quarters else {}
        previous = by_period[quarters[1]] if len(quarters) > 1 else None
        trend = [
            QuarterOut(
                period=p,
                holders=len(by_period[p]),
                shares=(held := sum(x.shares for x in by_period[p].values())),
                ownership=qi.ownership(held, _nearest_shares(shares, p)),
            )
            for p in reversed(quarters)
        ]
        before = f13.reporters(duck, quarters[1], cutoff) if previous is not None else None
        now_ = f13.reporters(duck, quarters[0], cutoff) if previous is not None else None
        holders = qi.top_holders(latest, previous, reported_before=before)
        out = InstitutionsOut(
            symbol=found.ticker,
            as_of=cutoff,
            period=quarters[0] if quarters else None,
            previous_period=quarters[1] if len(quarters) > 1 else None,
            holders=[_holder(h) for h in holders],
            holder_count=len(latest),
            new_count=qi.new_positions(latest, previous, before) if previous is not None else 0,
            sold_out_count=qi.sold_out(latest, previous, now_) if previous is not None else 0,
            trend=trend,
            matched=bool(securities),
            pending_cusips=f13.mapping_stats(duck)[1] if loaded else 0,
            datasets=[d.label for d in loaded],
        )
        return out, max((d.loaded_at for d in loaded), default=None)

    data, loaded_at = await asyncio.to_thread(compute)
    has_data = loaded_at is not None
    # Holders come only from loaded 13F data sets: none loaded → the capability gate.
    missing = [] if has_data else [Capability.OWNERSHIP_INSTITUTIONS.value]
    return Envelope(
        data=data,
        meta=Meta(
            provider="sec_edgar" if has_data else None,
            fetched_at=loaded_at,
            missing_capabilities=missing,
        ),
    )
