# SPDX-License-Identifier: AGPL-3.0-or-later
"""Graph endpoints (P2-07/P3-03, RG-1..RG-9)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from cerno.app.routes_providers import require_json
from cerno.app.schemas import Envelope, Meta
from cerno.graph.store import (
    ConcentrationFlag,
    FullGraphOut,
    GraphEdgeOut,
    GraphNodeOut,
    LeadLagRow,
    SankeyData,
    TableRowOut,
    dataset_stats,
    get_concentration_flags,
    get_ego_graph,
    get_full_graph,
    get_lead_lag,
    get_sankey_data,
    get_table,
    search_entities,
)
from cerno.jobs.tracker import JobInfo
from cerno.storage import Storage
from cerno.storage.models import Watchlist, WatchlistItem

router = APIRouter(prefix="/api/v1", tags=["graph"])
mutating = APIRouter(prefix="/api/v1", tags=["graph"], dependencies=[Depends(require_json)])


# ---------------------------------------------------------------------------
# Output schemas
# ---------------------------------------------------------------------------


class GraphNodeSchema(BaseModel):
    id: str
    name: str
    kind: str
    ticker: str | None
    country: str | None


class EvidenceSchema(BaseModel):
    url: str
    quote: str
    form: str
    filed: str


class GraphEdgeSchema(BaseModel):
    id: str
    src: str
    dst: str
    type: str
    weight: float | None
    weight_kind: str | None
    confidence: float
    method: str
    valid_from: str
    note: str | None
    evidence: list[EvidenceSchema]


class EgoGraphSchema(BaseModel):
    center: GraphNodeSchema
    nodes: list[GraphNodeSchema]
    edges: list[GraphEdgeSchema]


class TableRowSchema(BaseModel):
    entity: GraphNodeSchema
    type: str
    direction: str
    weight: float | None
    confidence: float
    method: str
    note: str | None


class GraphTableOut(BaseModel):
    rows: list[TableRowSchema]
    total: int


class GraphSearchOut(BaseModel):
    entities: list[GraphNodeSchema]


class GraphStatsOut(BaseModel):
    entities: int
    edges: int


class FullGraphSchema(BaseModel):
    entities: list[GraphNodeSchema]
    edges: list[GraphEdgeSchema]


# ---------------------------------------------------------------------------
# Converters
# ---------------------------------------------------------------------------


def _node(n: GraphNodeOut) -> GraphNodeSchema:
    return GraphNodeSchema(id=n.id, name=n.name, kind=n.kind, ticker=n.ticker, country=n.country)


def _edge(e: GraphEdgeOut) -> GraphEdgeSchema:
    return GraphEdgeSchema(
        id=e.id,
        src=e.src,
        dst=e.dst,
        type=e.type,
        weight=e.weight,
        weight_kind=e.weight_kind,
        confidence=e.confidence,
        method=e.method,
        valid_from=e.valid_from,
        note=e.note,
        evidence=[
            EvidenceSchema(url=ev.url, quote=ev.quote, form=ev.form, filed=ev.filed)
            for ev in e.evidence
        ],
    )


def _table_row(r: TableRowOut) -> TableRowSchema:
    return TableRowSchema(
        entity=_node(r.entity),
        type=r.type,
        direction=r.direction,
        weight=r.weight,
        confidence=r.confidence,
        method=r.method,
        note=r.note,
    )


def _storage(request: Request) -> Storage:
    return request.app.state.storage  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/graph/full", operation_id="getFullGraph")
async def get_full_graph_endpoint(request: Request) -> Envelope[FullGraphSchema]:
    """Return all entities and edges in the graph for the full-canvas explorer."""
    s = _storage(request)
    result: FullGraphOut = await asyncio.to_thread(get_full_graph, s.duck)
    return Envelope(
        data=FullGraphSchema(
            entities=[_node(e) for e in result.entities],
            edges=[_edge(e) for e in result.edges],
        ),
        meta=Meta(),
    )


@router.get("/graph/stats", operation_id="getGraphStats")
def get_graph_stats(request: Request) -> Envelope[GraphStatsOut]:
    s = _storage(request)
    stats = dataset_stats(s.duck)
    return Envelope(data=GraphStatsOut(**stats), meta=Meta())


@router.get("/graph/search", operation_id="searchGraphEntities")
async def search_graph_entities(
    request: Request, q: str = "", limit: int = 10
) -> Envelope[GraphSearchOut]:
    if not q.strip():
        return Envelope(data=GraphSearchOut(entities=[]), meta=Meta())
    s = _storage(request)
    results = await asyncio.to_thread(search_entities, s.duck, q.strip(), limit)
    return Envelope(data=GraphSearchOut(entities=[_node(e) for e in results]), meta=Meta())


@router.get("/graph/ego/{ticker_or_id}", operation_id="getEgoGraph")
async def get_ego_graph_endpoint(
    request: Request,
    ticker_or_id: str,
    direction: str = "both",
    types: str = "",
) -> Envelope[EgoGraphSchema]:
    edge_types = [t.strip() for t in types.split(",") if t.strip()] or None
    s = _storage(request)
    result = await asyncio.to_thread(get_ego_graph, s.duck, ticker_or_id, edge_types, direction)
    if result is None:
        raise HTTPException(404, f"Entity not found: {ticker_or_id!r}")
    return Envelope(
        data=EgoGraphSchema(
            center=_node(result.center),
            nodes=[_node(n) for n in result.nodes],
            edges=[_edge(e) for e in result.edges],
        ),
        meta=Meta(),
    )


@router.get("/graph/table/{ticker_or_id}", operation_id="getGraphTable")
async def get_graph_table(
    request: Request,
    ticker_or_id: str,
    sort_by: str = "confidence",
    sort_desc: bool = True,
) -> Envelope[GraphTableOut]:
    s = _storage(request)
    rows = await asyncio.to_thread(get_table, s.duck, ticker_or_id, sort_by, sort_desc)
    return Envelope(
        data=GraphTableOut(rows=[_table_row(r) for r in rows], total=len(rows)),
        meta=Meta(),
    )


# ---------------------------------------------------------------------------
# Graph v2 output schemas (P3-03, RG-2..RG-9)
# ---------------------------------------------------------------------------


class ExposureRowSchema(BaseModel):
    node_id: str
    ticker: str | None
    name: str | None
    tier: int
    exposure: float
    best_path: list[str]


class ExposureOut(BaseModel):
    center_id: str
    rows: list[ExposureRowSchema]


class ShockResultSchema(BaseModel):
    node_id: str
    ticker: str | None
    name: str
    tier: int
    exposure: float
    implied_impact: float
    actual_return: float | None
    priced_in: bool | None


class ShockOut(BaseModel):
    source: str
    shock_pct: float
    results: list[ShockResultSchema]


class SankeyNodeSchema(BaseModel):
    id: str
    name: str
    kind: str


class SankeyLinkSchema(BaseModel):
    source: str
    target: str
    value: float
    type: str


class SankeyOut(BaseModel):
    center: GraphNodeSchema
    nodes: list[SankeyNodeSchema]
    links: list[SankeyLinkSchema]


class ConcentrationFlagSchema(BaseModel):
    kind: str
    severity: str
    entity_id: str | None
    entity_name: str | None
    metric: str


class ConcentrationOut(BaseModel):
    flags: list[ConcentrationFlagSchema]


class LeadLagRowSchema(BaseModel):
    peer_id: str
    ticker: str | None
    name: str
    relation: str
    lead_days: int
    correlation: float
    divergence_pct: float


class LeadLagOut(BaseModel):
    rows: list[LeadLagRowSchema]


# ---------------------------------------------------------------------------
# Converters for v2 types
# ---------------------------------------------------------------------------


def _concentration(f: ConcentrationFlag) -> ConcentrationFlagSchema:
    return ConcentrationFlagSchema(
        kind=f.kind,
        severity=f.severity,
        entity_id=f.entity_id,
        entity_name=f.entity_name,
        metric=f.metric,
    )


def _lead_lag_row(r: LeadLagRow) -> LeadLagRowSchema:
    return LeadLagRowSchema(
        peer_id=r.peer_id,
        ticker=r.ticker,
        name=r.name,
        relation=r.relation,
        lead_days=r.lead_days,
        correlation=r.correlation,
        divergence_pct=r.divergence_pct,
    )


def _sankey(s: SankeyData) -> SankeyOut:
    return SankeyOut(
        center=_node(s.center),
        nodes=[SankeyNodeSchema(id=n.id, name=n.name, kind=n.kind) for n in s.nodes],
        links=[
            SankeyLinkSchema(source=k.source, target=k.target, value=k.value, type=k.type)
            for k in s.links
        ],
    )


# ---------------------------------------------------------------------------
# Exposure endpoints
# ---------------------------------------------------------------------------


@router.get("/graph/exposure/{ticker_or_id}", operation_id="getGraphExposure")
async def get_graph_exposure(request: Request, ticker_or_id: str) -> Envelope[ExposureOut]:
    """Return tier-2/3 exposure rows for an entity (from precomputed table or live BFS)."""
    from cerno.graph.traversal import get_exposure_rows

    s = _storage(request)
    # Resolve entity id
    with s.duck.cursor() as cur:
        cur.execute(
            "SELECT id FROM graph_entity WHERE upper(ticker) = ? OR id = ?",
            [ticker_or_id.upper(), ticker_or_id],
        )
        row = cur.fetchone()
    if row is None:
        raise HTTPException(404, f"Entity not found: {ticker_or_id!r}")
    center_id: str = row[0]
    rows = await asyncio.to_thread(get_exposure_rows, s.duck, center_id)

    # Enrich with name/ticker from entity table
    node_ids = list({r.node_id for r in rows})
    entity_meta: dict[str, tuple[str, str | None]] = {}
    if node_ids:
        ph = ",".join("?" * len(node_ids))
        with s.duck.cursor() as cur:
            cur.execute(
                f"SELECT id, name, ticker FROM graph_entity WHERE id IN ({ph})",  # noqa: S608
                node_ids,
            )
            entity_meta = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

    out_rows = [
        ExposureRowSchema(
            node_id=r.node_id,
            ticker=entity_meta.get(r.node_id, (None, None))[1],
            name=entity_meta.get(r.node_id, ("Unknown", None))[0],
            tier=r.tier,
            exposure=r.exposure,
            best_path=r.best_path,
        )
        for r in rows
    ]
    return Envelope(data=ExposureOut(center_id=center_id, rows=out_rows), meta=Meta())


# ---------------------------------------------------------------------------
# Shock simulator
# ---------------------------------------------------------------------------


@router.get("/graph/shock/{ticker_or_id}", operation_id="simulateShock")
async def simulate_shock_endpoint(
    request: Request,
    ticker_or_id: str,
    shock_pct: float = -0.10,
    lookback_days: int = 5,
) -> Envelope[ShockOut]:
    from cerno.graph.shock import simulate_shock

    s = _storage(request)
    results = await asyncio.to_thread(
        simulate_shock, s.duck, ticker_or_id, shock_pct, lookback_days
    )
    return Envelope(
        data=ShockOut(
            source=ticker_or_id.upper(),
            shock_pct=shock_pct,
            results=[
                ShockResultSchema(
                    node_id=r.node_id,
                    ticker=r.ticker,
                    name=r.name,
                    tier=r.tier,
                    exposure=r.exposure,
                    implied_impact=r.implied_impact,
                    actual_return=r.actual_return,
                    priced_in=r.priced_in,
                )
                for r in results
            ],
        ),
        meta=Meta(),
    )


# ---------------------------------------------------------------------------
# Sankey view
# ---------------------------------------------------------------------------


@router.get("/graph/sankey/{ticker_or_id}", operation_id="getGraphSankey")
async def get_graph_sankey(request: Request, ticker_or_id: str) -> Envelope[SankeyOut]:
    s = _storage(request)
    result = await asyncio.to_thread(get_sankey_data, s.duck, ticker_or_id)
    if result is None:
        raise HTTPException(404, f"Entity not found: {ticker_or_id!r}")
    return Envelope(data=_sankey(result), meta=Meta())


# ---------------------------------------------------------------------------
# Concentration risk flags
# ---------------------------------------------------------------------------


@router.get("/graph/concentration/{ticker_or_id}", operation_id="getConcentrationFlags")
async def get_concentration_flags_endpoint(
    request: Request, ticker_or_id: str
) -> Envelope[ConcentrationOut]:
    s = _storage(request)
    flags = await asyncio.to_thread(get_concentration_flags, s.duck, ticker_or_id)
    return Envelope(
        data=ConcentrationOut(flags=[_concentration(f) for f in flags]),
        meta=Meta(),
    )


# ---------------------------------------------------------------------------
# Lead-lag monitor
# ---------------------------------------------------------------------------


@router.get("/graph/lead-lag/{ticker_or_id}", operation_id="getLeadLag")
async def get_lead_lag_endpoint(
    request: Request,
    ticker_or_id: str,
    window_days: int = 60,
) -> Envelope[LeadLagOut]:
    s = _storage(request)
    rows = await asyncio.to_thread(get_lead_lag, s.duck, ticker_or_id, window_days)
    return Envelope(
        data=LeadLagOut(rows=[_lead_lag_row(r) for r in rows]),
        meta=Meta(),
    )


# ---------------------------------------------------------------------------
# Graph compose trigger  (accepts frontend watchlist symbols so they reach
# the job even though the watchlist lives only in localStorage)
# ---------------------------------------------------------------------------


class ComposeGraphIn(BaseModel):
    symbols: list[str] = Field(default_factory=list, max_length=200)


@mutating.post("/graph/compose", response_model=JobInfo, operation_id="triggerComposeGraph")
async def trigger_compose_graph(body: ComposeGraphIn, request: Request) -> JobInfo:
    """Sync watchlist symbols to SQLite then run the compose_graph job.

    The browser watchlist lives in localStorage only; this endpoint bridges
    that gap by writing the symbols into watchlist_item before the job reads
    them from SQLite.
    """
    s = _storage(request)
    tickers = [t.strip().upper() for t in body.symbols if t.strip()]

    if tickers:
        with s.sessions() as sess:
            wl = sess.execute(
                select(Watchlist).where(Watchlist.name == "__graph_compose__")
            ).scalar_one_or_none()
            if wl is None:
                wl = Watchlist(name="__graph_compose__", position=-1)
                sess.add(wl)
                sess.flush()

            for sym in tickers:
                sess.execute(
                    sqlite_insert(WatchlistItem)
                    .values(watchlist_id=wl.id, symbol=sym)
                    .on_conflict_do_nothing(index_elements=["watchlist_id", "symbol"])
                )
            sess.commit()

    from cerno.jobs.scheduler import JobScheduler

    scheduler: JobScheduler = request.app.state.scheduler
    return await scheduler.run_now("compose_graph")
