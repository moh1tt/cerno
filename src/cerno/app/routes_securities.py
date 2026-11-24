# SPDX-License-Identifier: AGPL-3.0-or-later
"""Security search for ⌘K (P1-05) and one security's page data (P1-06; M1 §4)."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.jobs.bars import Listing, fetch_recent
from cerno.plugin_sdk.capabilities import Capability
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.quant.insights import Category, Tone
from cerno.quant.registry import METRICS, Unit
from cerno.reference.taxonomy import taxonomy
from cerno.search.index import Hit, Match
from cerno.search.service import SearchService
from cerno.securities.resolve import Found, ensure_fundamentals, ensure_profile, resolve
from cerno.securities.snapshot import snapshot
from cerno.securities.stats import BENCHMARK, key_stats
from cerno.storage import Storage
from cerno.storage.duck import DuckDB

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


# --- one security (P1-06) ----------------------------------------------------------------


class StatOut(BaseModel):
    id: str = Field(description="Metric id; definitions at `GET /api/v1/metrics`.")
    value: float | None = Field(description="None when what's stored can't give it.")


class KeyStatsOut(BaseModel):
    as_of: date | None = Field(description="Last close the stats use.")
    price: float | None = None
    stats: list[StatOut]


class SecurityOut(BaseModel):
    symbol: str
    name: str
    exchange: str | None = None
    type: str | None = Field(default=None, description='"common", "etf", "adr", …')
    active: bool = True
    delisted_at: date | None = None
    figi: str | None = None
    cik: str | None = None
    sector: str | None = Field(default=None, description="Open taxonomy sector name.")
    industry: str | None = None
    sic: str | None = None
    country: str | None = None
    description: str | None = None
    website: str | None = None
    employees: int | None = None
    ipo_date: date | None = None
    profile_provider: str | None = None
    key_stats: KeyStatsOut


def _details(duck: DuckDB, found: Found) -> dict[str, object]:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT s.ticker, i.name, s.exchange, s.type, s.active, s.delisted_at, s.figi, "
            "i.cik, i.sector, i.industry, i.sic, i.country, i.description, i.website, "
            "i.employees, i.ipo_date, i.profile_provider "
            "FROM security s JOIN issuer i ON i.id = s.issuer_id WHERE s.id = ?",
            [found.security_id],
        ).fetchone()
    assert row is not None
    keys = [
        "symbol",
        "name",
        "exchange",
        "type",
        "active",
        "delisted_at",
        "figi",
        "cik",
        "sector",
        "industry",
        "sic",
        "country",
        "description",
        "website",
        "employees",
        "ipo_date",
        "profile_provider",
    ]
    out = dict(zip(keys, row, strict=True))
    tax = taxonomy()
    sector = tax.sector_by_id.get(str(out["sector"])) if out["sector"] else None
    industry = tax.industries.get(str(out["industry"])) if out["industry"] else None
    out["sector"] = sector.name if sector else None
    out["industry"] = industry.name if industry else None
    return out


async def _priced(layer: ProviderLayer, duck: DuckDB, found: Found, now: datetime) -> None:
    with contextlib.suppress(MissingCapabilityError, AllProvidersFailedError):
        await fetch_recent(layer, duck, Listing(found.security_id, found.ticker), now)


async def ensure_benchmark(layer: ProviderLayer, duck: DuckDB, found: Found, now: datetime) -> None:
    """Beta needs the benchmark's prices: store them on first use (one bars call)."""
    if found.ticker == BENCHMARK:
        return
    bench = await resolve(layer, duck, BENCHMARK, now)
    if bench is not None:
        await _priced(layer, duck, bench, now)


@router.get(
    "/securities/{symbol}", response_model=Envelope[SecurityOut], operation_id="getSecurity"
)
async def get_security(request: Request, symbol: str) -> Envelope[SecurityOut]:
    """Identity, company profile and key stats. A ticker not stored yet is looked up and
    added (one call), and a missing or stale profile is fetched (one call)."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    now = datetime.now(UTC)
    found = await resolve(layer, storage.duck, symbol, now)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    await asyncio.gather(
        _priced(layer, storage.duck, found, now),
        ensure_benchmark(layer, storage.duck, found, now),
        ensure_profile(layer, storage.duck, found, now),
        ensure_fundamentals(layer, storage.duck, found, now),
    )
    details, stats = await asyncio.gather(
        asyncio.to_thread(_details, storage.duck, found),
        asyncio.to_thread(key_stats, storage.duck, found, now),
    )
    return Envelope(
        data=SecurityOut.model_validate(
            details
            | {
                "key_stats": KeyStatsOut(
                    as_of=stats.as_of,
                    price=stats.price,
                    stats=[StatOut(id=k, value=v) for k, v in stats.values.items()],
                )
            }
        ),
        meta=Meta(
            provider=str(details["profile_provider"]) if details["profile_provider"] else None,
            missing_capabilities=layer.router.missing(
                [Capability.REFERENCE_PROFILE, Capability.BARS_DAILY, Capability.NEWS_HEADLINES]
            ),
        ),
    )


class EvidenceOut(BaseModel):
    tab: str = Field(description="Ticker-page tab that shows the evidence.")
    indicators: list[str] = Field(description="Chart indicators to switch on (`ind` specs).")
    compare: list[str] = Field(description="Symbols to overlay on the chart.")
    range: str | None = Field(description="Chart range, e.g. `1Y`.")
    metric: str | None = Field(description="Metric registry id the claim rests on.")


class InsightOut(BaseModel):
    id: str = Field(description="Template id.")
    category: Category
    tone: Tone
    text: str
    score: float = Field(description="Salience in [0, 1]; the most salient come first.")
    evidence: EvidenceOut
    values: dict[str, float] = Field(description="The numbers the sentence quotes, unrounded.")


class SnapshotOut(BaseModel):
    symbol: str
    as_of: date | None = Field(description="Last close the insights use.")
    insights: list[InsightOut] = Field(description="Up to three, most salient first.")


@router.get(
    "/securities/{symbol}/snapshot",
    response_model=Envelope[SnapshotOut],
    operation_id="getSecuritySnapshot",
)
async def get_snapshot(request: Request, symbol: str) -> Envelope[SnapshotOut]:
    """Cerno Snapshot (EQ-2): up to three insights from deterministic templates over prices
    and filings, each linked to its evidence."""
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    now = datetime.now(UTC)
    found = await resolve(layer, storage.duck, symbol, now)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    await asyncio.gather(
        _priced(layer, storage.duck, found, now),
        ensure_benchmark(layer, storage.duck, found, now),
        ensure_fundamentals(layer, storage.duck, found, now),
    )
    snap = await asyncio.to_thread(snapshot, storage.duck, found, now)
    return Envelope(
        data=SnapshotOut(
            symbol=found.ticker,
            as_of=snap.as_of,
            insights=[
                InsightOut(
                    id=i.id, category=i.category, tone=i.tone, text=i.text, score=i.score,
                    evidence=EvidenceOut(
                        tab=i.evidence.tab, indicators=list(i.evidence.indicators),
                        compare=list(i.evidence.compare), range=i.evidence.range,
                        metric=i.evidence.metric,
                    ),
                    values=i.values,
                )
                for i in snap.insights
            ],
        ),
        meta=Meta(
            missing_capabilities=layer.router.missing(
                [Capability.BARS_DAILY, Capability.FUNDAMENTALS_FACTS_ASREPORTED]
            ),
        ),
    )  # fmt: skip


class MetricOut(BaseModel):
    id: str
    version: int
    label: str
    unit: Unit
    formula: str
    description: str
    code: str


@router.get("/metrics", response_model=Envelope[list[MetricOut]], operation_id="getMetrics")
async def get_metrics() -> Envelope[list[MetricOut]]:
    """Metric registry: what each number means and how it's computed (methodology §10)."""
    return Envelope(
        data=[
            MetricOut(
                id=m.id,
                version=m.version,
                label=m.label,
                unit=m.unit,
                formula=m.formula,
                description=m.description,
                code=m.code,
            )
            for m in METRICS.values()
        ]
    )
