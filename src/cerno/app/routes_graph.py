# SPDX-License-Identifier: AGPL-3.0-or-later
"""Graph endpoints (P2-07, RG-1..RG-4)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from cerno.app.schemas import Envelope, Meta
from cerno.graph.store import (
    GraphEdgeOut,
    GraphNodeOut,
    TableRowOut,
    dataset_stats,
    get_ego_graph,
    get_table,
    search_entities,
)
from cerno.storage import Storage

router = APIRouter(prefix="/api/v1", tags=["graph"])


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


# ---------------------------------------------------------------------------
# Converters
# ---------------------------------------------------------------------------


def _node(n: GraphNodeOut) -> GraphNodeSchema:
    return GraphNodeSchema(id=n.id, name=n.name, kind=n.kind, ticker=n.ticker, country=n.country)


def _edge(e: GraphEdgeOut) -> GraphEdgeSchema:
    return GraphEdgeSchema(
        id=e.id, src=e.src, dst=e.dst, type=e.type,
        weight=e.weight, weight_kind=e.weight_kind,
        confidence=e.confidence, method=e.method,
        valid_from=e.valid_from, note=e.note,
        evidence=[
            EvidenceSchema(url=ev.url, quote=ev.quote, form=ev.form, filed=ev.filed)
            for ev in e.evidence
        ],
    )


def _table_row(r: TableRowOut) -> TableRowSchema:
    return TableRowSchema(
        entity=_node(r.entity), type=r.type, direction=r.direction,
        weight=r.weight, confidence=r.confidence, method=r.method, note=r.note,
    )


def _storage(request: Request) -> Storage:
    return request.app.state.storage  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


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
