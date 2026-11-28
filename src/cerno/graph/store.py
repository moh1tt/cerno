# SPDX-License-Identifier: AGPL-3.0-or-later
"""DuckDB persistence and query layer for the relationship graph (P2-07, RG-1..RG-4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from cerno.graph.dataset import load_dataset
from cerno.storage.duck import DuckDB

# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------


def ingest_dataset(duck: DuckDB, dataset_dir: Path) -> tuple[int, int]:
    """Load entities.jsonl + edges.jsonl into DuckDB. Returns (n_entities, n_edges)."""
    if not (dataset_dir / "entities.jsonl").exists():
        return 0, 0

    entities, edges = load_dataset(dataset_dir)

    with duck.cursor() as cur:
        cur.execute("DELETE FROM graph_evidence")
        cur.execute("DELETE FROM graph_edge")
        cur.execute("DELETE FROM graph_entity")

        cur.executemany(
            "INSERT INTO graph_entity (id, name, kind, ticker, country) VALUES (?, ?, ?, ?, ?)",
            [(e.id, e.name, e.kind, e.ticker, e.country) for e in entities.values()],
        )
        cur.executemany(
            """INSERT INTO graph_edge
               (id, src, dst, type, weight, weight_kind, confidence,
                method, valid_from, valid_to, last_verified_at, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    e.id, e.src, e.dst, e.type, e.weight, e.weight_kind,
                    e.confidence, e.method, e.valid_from, e.valid_to,
                    e.last_verified_at, e.note,
                )
                for e in edges
            ],
        )
        evidence_rows = [
            (e.id, ev.url, ev.quote, ev.form, ev.filed)
            for e in edges
            for ev in e.evidence
        ]
        cur.executemany(
            "INSERT INTO graph_evidence (edge_id, url, quote, form, filed) VALUES (?, ?, ?, ?, ?)",
            evidence_rows,
        )

    return len(entities), len(edges)


# ---------------------------------------------------------------------------
# Query result types
# ---------------------------------------------------------------------------


@dataclass
class GraphNodeOut:
    id: str
    name: str
    kind: str
    ticker: str | None
    country: str | None


@dataclass
class EvidenceOut:
    url: str
    quote: str
    form: str
    filed: str


@dataclass
class GraphEdgeOut:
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
    evidence: list[EvidenceOut] = field(default_factory=list)


@dataclass
class EgoGraphOut:
    center: GraphNodeOut
    nodes: list[GraphNodeOut]
    edges: list[GraphEdgeOut]


@dataclass
class TableRowOut:
    entity: GraphNodeOut
    type: str
    direction: str    # "upstream" | "downstream" | "peer"
    weight: float | None
    confidence: float
    method: str
    note: str | None


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def _lookup_entity(duck: DuckDB, ticker_or_id: str) -> str | None:
    """Return entity id for a ticker or entity id string."""
    q = ticker_or_id.upper()
    with duck.cursor() as cur:
        # Try as ticker first
        cur.execute("SELECT id FROM graph_entity WHERE upper(ticker) = ?", [q])
        row = cur.fetchone()
        if row:
            return str(row[0])
        # Try as entity id
        cur.execute("SELECT id FROM graph_entity WHERE id = ?", [ticker_or_id])
        row = cur.fetchone()
        if row:
            return str(row[0])
    return None


def _fetch_entity(duck: DuckDB, entity_id: str) -> GraphNodeOut | None:
    with duck.cursor() as cur:
        cur.execute(
            "SELECT id, name, kind, ticker, country FROM graph_entity WHERE id = ?",
            [entity_id],
        )
        row = cur.fetchone()
    if row is None:
        return None
    return GraphNodeOut(id=row[0], name=row[1], kind=row[2], ticker=row[3], country=row[4])


def _fetch_evidence(duck: DuckDB, edge_ids: list[str]) -> dict[str, list[EvidenceOut]]:
    if not edge_ids:
        return {}
    placeholders = ",".join("?" * len(edge_ids))
    # Field list is static; only placeholders are parameterized — no injection risk.
    sql_ev = (
        "SELECT edge_id, url, quote, form, filed FROM graph_evidence"  # noqa: S608
        f" WHERE edge_id IN ({placeholders})"
    )
    with duck.cursor() as cur:
        cur.execute(sql_ev, edge_ids)
        rows = cur.fetchall()
    result: dict[str, list[EvidenceOut]] = {}
    for edge_id, url, quote, form, filed in rows:
        result.setdefault(edge_id, []).append(
            EvidenceOut(url=url, quote=quote, form=form, filed=str(filed))
        )
    return result


def get_ego_graph(
    duck: DuckDB,
    ticker_or_id: str,
    edge_types: list[str] | None = None,
    direction: str = "both",  # "upstream" | "downstream" | "both"
) -> EgoGraphOut | None:
    """Return tier-1 ego graph for the given entity."""
    center_id = _lookup_entity(duck, ticker_or_id)
    if center_id is None:
        return None

    center = _fetch_entity(duck, center_id)
    if center is None:
        return None

    # Build edge filter
    type_filter = ""
    type_params: list[str] = []
    if edge_types:
        placeholders = ",".join("?" * len(edge_types))
        type_filter = f" AND type IN ({placeholders})"
        type_params = edge_types

    cols = "id, src, dst, type, weight, weight_kind, confidence, method, valid_from, note"
    with duck.cursor() as cur:
        if direction == "downstream":
            cur.execute(
                f"SELECT {cols} FROM graph_edge WHERE src = ?{type_filter}",  # noqa: S608
                [center_id, *type_params],
            )
        elif direction == "upstream":
            cur.execute(
                f"SELECT {cols} FROM graph_edge WHERE dst = ?{type_filter}",  # noqa: S608
                [center_id, *type_params],
            )
        else:  # both
            cur.execute(
                f"SELECT {cols} FROM graph_edge WHERE (src = ? OR dst = ?){type_filter}",  # noqa: S608
                [center_id, center_id, *type_params],
            )
        edge_rows = cur.fetchall()

    edge_ids = [r[0] for r in edge_rows]
    evidence_map = _fetch_evidence(duck, edge_ids)

    edges: list[GraphEdgeOut] = []
    neighbor_ids: set[str] = set()
    for row in edge_rows:
        eid, src, dst, etype, weight, wk, conf, method, vf, note = row
        neighbor_ids.add(dst if src == center_id else src)
        edges.append(
            GraphEdgeOut(
                id=eid, src=src, dst=dst, type=etype, weight=weight,
                weight_kind=wk, confidence=conf, method=method,
                valid_from=str(vf), note=note,
                evidence=evidence_map.get(eid, []),
            )
        )

    nodes: list[GraphNodeOut] = []
    if neighbor_ids:
        placeholders = ",".join("?" * len(neighbor_ids))
        with duck.cursor() as cur:
            cur.execute(
                "SELECT id, name, kind, ticker, country FROM graph_entity"  # noqa: S608
                f" WHERE id IN ({placeholders})",
                list(neighbor_ids),
            )
            for row in cur.fetchall():
                nodes.append(
                    GraphNodeOut(id=row[0], name=row[1], kind=row[2], ticker=row[3], country=row[4])
                )

    return EgoGraphOut(center=center, nodes=nodes, edges=edges)


def get_table(
    duck: DuckDB,
    ticker_or_id: str,
    sort_by: str = "confidence",
    sort_desc: bool = True,
) -> list[TableRowOut]:
    """Return flat table of tier-1 counterparties."""
    center_id = _lookup_entity(duck, ticker_or_id)
    if center_id is None:
        return []

    safe_sort = frozenset(["confidence", "weight", "type"])
    sort_col = sort_by if sort_by in safe_sort else "confidence"
    order = "DESC" if sort_desc else "ASC"

    # sort_col and order are allow-listed above — no injection risk.
    sql = (
        "SELECT"  # noqa: S608
        " e.id AS eid, e.src, e.dst, e.type, e.weight, e.confidence, e.method, e.note,"
        " n.id, n.name, n.kind, n.ticker, n.country"
        " FROM graph_edge e"
        " JOIN graph_entity n ON n.id = CASE WHEN e.src = ? THEN e.dst ELSE e.src END"
        " WHERE e.src = ? OR e.dst = ?"
        f" ORDER BY e.{sort_col} {order}"
    )
    with duck.cursor() as cur:
        cur.execute(sql, [center_id, center_id, center_id])
        rows = cur.fetchall()

    result: list[TableRowOut] = []
    for row in rows:
        _eid, src, _dst, etype, weight, conf, method, note, nid, nname, nkind, nticker, ncountry = row  # noqa: E501
        direction = "downstream" if src == center_id else "upstream"
        if etype in ("COMPETES_WITH", "PARTNERS_WITH"):
            direction = "peer"
        result.append(
            TableRowOut(
                entity=GraphNodeOut(
                    id=nid, name=nname, kind=nkind, ticker=nticker, country=ncountry
                ),
                type=etype,
                direction=direction,
                weight=weight,
                confidence=conf,
                method=method,
                note=note,
            )
        )
    return result


def search_entities(duck: DuckDB, q: str, limit: int = 10) -> list[GraphNodeOut]:
    if not q.strip():
        return []
    q_like = f"%{q.upper()}%"
    with duck.cursor() as cur:
        cur.execute(
            """SELECT id, name, kind, ticker, country FROM graph_entity
               WHERE upper(name) LIKE ? OR upper(ticker) LIKE ?
               LIMIT ?""",
            [q_like, q_like, limit],
        )
        return [
            GraphNodeOut(id=r[0], name=r[1], kind=r[2], ticker=r[3], country=r[4])
            for r in cur.fetchall()
        ]


def dataset_stats(duck: DuckDB) -> dict[str, int]:
    with duck.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM graph_entity")
        n_entities: int = cur.fetchone()[0]  # type: ignore[index]
        cur.execute("SELECT COUNT(*) FROM graph_edge")
        n_edges: int = cur.fetchone()[0]  # type: ignore[index]
    return {"entities": n_entities, "edges": n_edges}
