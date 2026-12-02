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
                    e.id,
                    e.src,
                    e.dst,
                    e.type,
                    e.weight,
                    e.weight_kind,
                    e.confidence,
                    e.method,
                    e.valid_from,
                    e.valid_to,
                    e.last_verified_at,
                    e.note,
                )
                for e in edges
            ],
        )
        evidence_rows = [
            (e.id, ev.url, ev.quote, ev.form, ev.filed) for e in edges for ev in e.evidence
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
    direction: str  # "upstream" | "downstream" | "peer"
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
                id=eid,
                src=src,
                dst=dst,
                type=etype,
                weight=weight,
                weight_kind=wk,
                confidence=conf,
                method=method,
                valid_from=str(vf),
                note=note,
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
        _eid, src, _dst, etype, weight, conf, method, note, nid, nname, nkind, nticker, ncountry = (
            row
        )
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


@dataclass
class FullGraphOut:
    entities: list[GraphNodeOut]
    edges: list[GraphEdgeOut]


def get_full_graph(duck: DuckDB) -> FullGraphOut:
    """Return every entity and edge in the graph (used by the full-canvas explorer view)."""
    cols = "id, name, kind, ticker, country"
    with duck.cursor() as cur:
        cur.execute(f"SELECT {cols} FROM graph_entity ORDER BY name")  # noqa: S608
        entities = [
            GraphNodeOut(id=r[0], name=r[1], kind=r[2], ticker=r[3], country=r[4])
            for r in cur.fetchall()
        ]

    ecols = "id, src, dst, type, weight, weight_kind, confidence, method, valid_from, note"
    with duck.cursor() as cur:
        cur.execute(f"SELECT {ecols} FROM graph_edge")  # noqa: S608
        edge_rows = cur.fetchall()

    edge_ids = [r[0] for r in edge_rows]
    evidence_map = _fetch_evidence(duck, edge_ids)

    edges = [
        GraphEdgeOut(
            id=r[0],
            src=r[1],
            dst=r[2],
            type=r[3],
            weight=r[4],
            weight_kind=r[5],
            confidence=float(r[6]),
            method=r[7],
            valid_from=str(r[8]),
            note=r[9],
            evidence=evidence_map.get(r[0], []),
        )
        for r in edge_rows
    ]
    return FullGraphOut(entities=entities, edges=edges)


# ---------------------------------------------------------------------------
# Sankey data (RG-2)
# ---------------------------------------------------------------------------


@dataclass
class SankeyNode:
    id: str
    name: str
    kind: str


@dataclass
class SankeyLink:
    source: str  # entity id
    target: str  # entity id
    value: float  # normalized weight (0-1)
    type: str


@dataclass
class SankeyData:
    center: GraphNodeOut
    nodes: list[SankeyNode]
    links: list[SankeyLink]


def get_sankey_data(duck: DuckDB, ticker_or_id: str) -> SankeyData | None:
    """Return upstream→center→downstream Sankey data for revenue flow."""
    center_id = _lookup_entity(duck, ticker_or_id)
    if center_id is None:
        return None
    center = _fetch_entity(duck, center_id)
    if center is None:
        return None

    # Gather direct SUPPLIES edges (up to 25 each direction)
    with duck.cursor() as cur:
        cur.execute(
            """SELECT e.src, e.dst, e.weight, e.type,
                      n1.name AS src_name, n1.kind AS src_kind,
                      n2.name AS dst_name, n2.kind AS dst_kind
               FROM graph_edge e
               JOIN graph_entity n1 ON n1.id = e.src
               JOIN graph_entity n2 ON n2.id = e.dst
               WHERE (e.src = ? OR e.dst = ?) AND e.type = 'SUPPLIES'
               ORDER BY COALESCE(e.weight, 0) DESC
               LIMIT 50""",
            [center_id, center_id],
        )
        rows = cur.fetchall()

    nodes_map: dict[str, SankeyNode] = {
        center_id: SankeyNode(id=center_id, name=center.name, kind=center.kind)
    }
    links: list[SankeyLink] = []
    for src, dst, weight, etype, src_name, src_kind, dst_name, dst_kind in rows:
        if src not in nodes_map:
            nodes_map[src] = SankeyNode(id=src, name=src_name, kind=src_kind)
        if dst not in nodes_map:
            nodes_map[dst] = SankeyNode(id=dst, name=dst_name, kind=dst_kind)
        links.append(
            SankeyLink(
                source=src,
                target=dst,
                value=float(weight) if weight is not None else 0.1,
                type=etype,
            )
        )

    return SankeyData(
        center=center,
        nodes=list(nodes_map.values()),
        links=links,
    )


# ---------------------------------------------------------------------------
# Concentration risk flags (RG-8)
# ---------------------------------------------------------------------------


@dataclass
class ConcentrationFlag:
    kind: str  # "single_customer" | "single_supplier" | "geo_concentration"
    severity: str  # "high" | "medium"
    entity_id: str | None
    entity_name: str | None
    metric: str  # human-readable description of the finding


def get_concentration_flags(duck: DuckDB, ticker_or_id: str) -> list[ConcentrationFlag]:
    """Detect concentration risk for the given entity."""
    center_id = _lookup_entity(duck, ticker_or_id)
    if center_id is None:
        return []

    flags: list[ConcentrationFlag] = []

    # 1. Single customer >25% of supplier's revenue
    with duck.cursor() as cur:
        cur.execute(
            """SELECT e.dst, n.name, e.weight
               FROM graph_edge e
               JOIN graph_entity n ON n.id = e.dst
               WHERE e.src = ? AND e.type = 'SUPPLIES' AND e.weight IS NOT NULL
               ORDER BY e.weight DESC""",
            [center_id],
        )
        customer_rows = cur.fetchall()

    for dst_id, dst_name, weight in customer_rows:
        if weight is not None and float(weight) >= 0.25:
            flags.append(
                ConcentrationFlag(
                    kind="single_customer",
                    severity="high" if float(weight) >= 0.4 else "medium",
                    entity_id=dst_id,
                    entity_name=dst_name,
                    metric=f"{dst_name} accounts for {float(weight) * 100:.0f}% of revenue",
                )
            )

    # 2. Single-source supplier (only 1 SUPPLIES edge where center is destination)
    with duck.cursor() as cur:
        cur.execute(
            """SELECT COUNT(*), MIN(n.name), MIN(e.src)
               FROM graph_edge e
               JOIN graph_entity n ON n.id = e.src
               WHERE e.dst = ? AND e.type = 'SUPPLIES'""",
            [center_id],
        )
        row = cur.fetchone()

    if row and row[0] == 1 and row[1] is not None:
        flags.append(
            ConcentrationFlag(
                kind="single_supplier",
                severity="high",
                entity_id=row[2],
                entity_name=row[1],
                metric=f"{row[1]} is the sole disclosed supplier",
            )
        )

    # 3. Geographic concentration: >40% of tier-1 suppliers from one country
    with duck.cursor() as cur:
        cur.execute(
            """SELECT n.country, COUNT(*) AS cnt
               FROM graph_edge e
               JOIN graph_entity n ON n.id = e.src
               WHERE e.dst = ? AND e.type = 'SUPPLIES'
                 AND n.country IS NOT NULL
               GROUP BY n.country
               ORDER BY cnt DESC
               LIMIT 5""",
            [center_id],
        )
        geo_rows = cur.fetchall()

    total_suppliers = sum(r[1] for r in geo_rows)
    for country, cnt in geo_rows:
        if total_suppliers > 1 and cnt / total_suppliers >= 0.4:
            flags.append(
                ConcentrationFlag(
                    kind="geo_concentration",
                    severity="high" if cnt / total_suppliers >= 0.6 else "medium",
                    entity_id=None,
                    entity_name=None,
                    metric=f"{cnt}/{total_suppliers} tier-1 suppliers are in {country}",
                )
            )

    return flags


# ---------------------------------------------------------------------------
# Lead-lag monitor (RG-7)
# ---------------------------------------------------------------------------


@dataclass
class LeadLagRow:
    peer_id: str
    ticker: str | None
    name: str
    relation: str  # edge type
    lead_days: int  # positive = peer leads center, negative = center leads peer
    correlation: float  # rolling 60-day correlation at best lag
    divergence_pct: float  # (peer_30d - center_30d) × 100


def get_lead_lag(duck: DuckDB, ticker_or_id: str, window_days: int = 60) -> list[LeadLagRow]:
    """Compute rolling lead-lag between center and its tier-1 counterparties."""
    center_id = _lookup_entity(duck, ticker_or_id)
    if center_id is None:
        return []
    center_entity = _fetch_entity(duck, center_id)
    if center_entity is None or center_entity.ticker is None:
        return []

    center_ticker = center_entity.ticker

    # Get tier-1 counterparties with tickers
    with duck.cursor() as cur:
        cur.execute(
            """SELECT e.src, e.dst, e.type, n.id, n.ticker, n.name
               FROM graph_edge e
               JOIN graph_entity n ON n.id = CASE WHEN e.src = ? THEN e.dst ELSE e.src END
               WHERE (e.src = ? OR e.dst = ?) AND n.ticker IS NOT NULL
               LIMIT 20""",
            [center_id, center_id, center_id],
        )
        peer_rows = cur.fetchall()

    if not peer_rows:
        return []

    all_tickers = [center_ticker] + [r[4] for r in peer_rows]
    t_ph = ",".join("?" * len(all_tickers))

    # Load last (window_days + 10) days of daily returns
    with duck.cursor() as cur:
        cur.execute(
            f"""SELECT ticker, date, close FROM bar_1d
                WHERE ticker IN ({t_ph})
                ORDER BY ticker, date""",  # noqa: S608
            all_tickers,
        )
        price_rows = cur.fetchall()

    from collections import defaultdict

    prices: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for ticker, date, close in price_rows:
        prices[ticker].append((str(date), float(close)))

    def _returns(series: list[tuple[str, float]]) -> list[float]:
        result = []
        for i in range(1, len(series)):
            prev = series[i - 1][1]
            curr = series[i][1]
            if prev > 0:
                result.append((curr - prev) / prev)
        return result

    center_rets = _returns(prices.get(center_ticker, []))
    if not center_rets:
        return []

    def _correlation(a: list[float], b: list[float]) -> float:
        n = min(len(a), len(b), window_days)
        if n < 10:
            return 0.0
        a2, b2 = a[-n:], b[-n:]
        mean_a = sum(a2) / n
        mean_b = sum(b2) / n
        num = sum((x - mean_a) * (y - mean_b) for x, y in zip(a2, b2, strict=False))
        den_a = sum((x - mean_a) ** 2 for x in a2) ** 0.5
        den_b = sum((y - mean_b) ** 2 for y in b2) ** 0.5
        if den_a == 0 or den_b == 0:
            return 0.0
        return float(num / (den_a * den_b))

    def _best_lag(a: list[float], b: list[float], max_lag: int = 5) -> tuple[int, float]:
        best_lag, best_corr = 0, _correlation(a, b)
        for lag in range(1, max_lag + 1):
            if lag < len(b):
                corr = _correlation(a, b[lag:])
                if abs(corr) > abs(best_corr):
                    best_corr, best_lag = corr, lag
            if lag < len(a):
                corr = _correlation(a[lag:], b)
                if abs(corr) > abs(best_corr):
                    best_corr, best_lag = corr, -lag
        return best_lag, best_corr

    def _recent_30d_return(series: list[tuple[str, float]]) -> float:
        if len(series) < 2:
            return 0.0
        lookback = min(30, len(series) - 1)
        return (series[-1][1] - series[-lookback - 1][1]) / max(series[-lookback - 1][1], 1e-9)

    center_30d = _recent_30d_return(prices.get(center_ticker, []))

    results: list[LeadLagRow] = []
    for _src, _dst, etype, nid, nticker, nname in peer_rows:
        peer_rets = _returns(prices.get(nticker, []))
        if not peer_rets:
            continue
        lead_days, corr = _best_lag(center_rets, peer_rets)
        peer_30d = _recent_30d_return(prices.get(nticker, []))
        divergence = (peer_30d - center_30d) * 100
        results.append(
            LeadLagRow(
                peer_id=nid,
                ticker=nticker,
                name=nname,
                relation=etype,
                lead_days=lead_days,
                correlation=round(corr, 3),
                divergence_pct=round(divergence, 2),
            )
        )

    results.sort(key=lambda r: abs(r.divergence_pct), reverse=True)
    return results
