# SPDX-License-Identifier: AGPL-3.0-or-later
"""Multi-hop graph traversal and exposure precompute (P3-03, RG-5..RG-9).

Tier definitions:
  Tier-1 = direct edges (already in get_ego_graph).
  Tier-2 = 2-hop along SUPPLIES or OWNS (not COMPETES_WITH/PARTNERS_WITH).
  Tier-3 = 3-hop along the same chainable types.

Path exposure: product of normalized weights × product of confidences.
  E(path) = Π w_i · Π c_i  (PRD §4)
Paths with E < MIN_EXPOSURE are pruned; at most MAX_PATHS_PER_NODE kept per target.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

from cerno.storage.duck import DuckDB

# Chainable edge types for tier-2/3 (competitors/partners stop at tier-1)
CHAINABLE: frozenset[str] = frozenset({"SUPPLIES", "OWNS", "SUBSIDIARY_OF", "INVESTS_IN"})
MIN_EXPOSURE: float = 0.005
MAX_PATHS_PER_NODE: int = 50
MAX_FAN_OUT: int = 25  # max neighbors per node by weight


class _Edge(NamedTuple):
    id: str
    src: str
    dst: str
    type: str
    weight: float | None  # None → treat as 1.0 for path arithmetic
    confidence: float


@dataclass
class ExposureRow:
    node_id: str
    tier: int
    exposure: float
    best_path: list[str]  # edge ids


@dataclass
class _PathState:
    node_id: str
    tier: int
    exposure: float
    path: list[str] = field(default_factory=list)
    can_chain: bool = True  # False once a non-chainable edge was traversed


def _load_edges(duck: DuckDB) -> dict[str, list[_Edge]]:
    """Load all edges into an adjacency list keyed by src AND dst (undirected walk)."""
    with duck.cursor() as cur:
        cur.execute("SELECT id, src, dst, type, weight, confidence FROM graph_edge")
        rows = cur.fetchall()

    adj: dict[str, list[_Edge]] = defaultdict(list)
    for eid, src, dst, etype, weight, conf in rows:
        e = _Edge(id=eid, src=src, dst=dst, type=etype, weight=weight, confidence=conf)
        adj[src].append(e)
        adj[dst].append(e)  # traverse in both directions
    return adj


def _effective_weight(e: _Edge) -> float:
    return float(e.weight) if e.weight is not None else 1.0


def compute_exposure_for_entity(
    adj: dict[str, list[_Edge]],
    center_id: str,
    max_tier: int = 3,
) -> list[ExposureRow]:
    """BFS from center_id, up to max_tier hops along CHAINABLE edge types."""
    best: dict[str, ExposureRow] = {}

    # Queue: (current_node, tier, accumulated_exposure, path_edge_ids, visited_nodes)
    queue: list[_PathState] = [_PathState(node_id=center_id, tier=0, exposure=1.0)]
    # Track (node, tier) pairs to avoid re-visiting with worse exposure
    seen: dict[tuple[str, int], float] = {(center_id, 0): 1.0}

    while queue:
        state = queue.pop(0)
        if state.tier >= max_tier:
            continue

        # Fan out — sort neighbors by weight desc, cap at MAX_FAN_OUT
        neighbors = adj.get(state.node_id, [])
        # At tier-1+, only follow chainable types; skip entirely if we arrived via non-chainable
        if state.tier > 0:
            if not state.can_chain:
                continue
            neighbors = [e for e in neighbors if e.type in CHAINABLE]
        neighbors_sorted = sorted(neighbors, key=_effective_weight, reverse=True)[:MAX_FAN_OUT]

        for edge in neighbors_sorted:
            neighbor = edge.dst if edge.src == state.node_id else edge.src
            if neighbor in set(state.path):
                continue  # simple-path only

            if neighbor == center_id:
                continue

            w = _effective_weight(edge)
            path_exposure = state.exposure * w * edge.confidence
            if path_exposure < MIN_EXPOSURE:
                continue

            new_tier = state.tier + 1
            key = (neighbor, new_tier)
            if seen.get(key, -1.0) >= path_exposure:
                continue
            seen[key] = path_exposure

            new_path = [*state.path, edge.id]
            new_state = _PathState(
                node_id=neighbor,
                tier=new_tier,
                exposure=path_exposure,
                path=new_path,
                can_chain=edge.type in CHAINABLE,
            )
            queue.append(new_state)

            # Update best exposure for this neighbor
            existing = best.get(neighbor)
            if existing is None or path_exposure > existing.exposure:
                best[neighbor] = ExposureRow(
                    node_id=neighbor,
                    tier=new_tier,
                    exposure=path_exposure,
                    best_path=new_path,
                )

    # Cap total results per PRD (200 per entity, by exposure desc)
    rows = sorted(best.values(), key=lambda r: r.exposure, reverse=True)[:200]
    return rows


def precompute_all_exposures(duck: DuckDB) -> int:
    """Recompute exposure_precomputed for every entity. Returns row count written."""
    adj = _load_edges(duck)
    with duck.cursor() as cur:
        cur.execute("SELECT id FROM graph_entity")
        entity_ids = [r[0] for r in cur.fetchall()]

    all_rows: list[tuple[str, str, int, float, str]] = []
    for center_id in entity_ids:
        rows = compute_exposure_for_entity(adj, center_id)
        for r in rows:
            all_rows.append(
                (
                    center_id,
                    r.node_id,
                    r.tier,
                    r.exposure,
                    json.dumps(r.best_path),
                )
            )

    with duck.cursor() as cur:
        cur.execute("DELETE FROM exposure_precomputed")
        cur.executemany(
            "INSERT INTO exposure_precomputed (center_id, node_id, tier, exposure, best_path)"
            " VALUES (?, ?, ?, ?, ?)",
            all_rows,
        )
    return len(all_rows)


def get_exposure_rows(duck: DuckDB, center_id: str) -> list[ExposureRow]:
    """Read precomputed exposure from DuckDB; fall back to live BFS if empty."""
    with duck.cursor() as cur:
        cur.execute(
            "SELECT node_id, tier, exposure, best_path"
            " FROM exposure_precomputed WHERE center_id = ?"
            " ORDER BY exposure DESC LIMIT 200",
            [center_id],
        )
        rows = cur.fetchall()

    if rows:
        return [
            ExposureRow(
                node_id=r[0],
                tier=r[1],
                exposure=r[2],
                best_path=json.loads(r[3]),
            )
            for r in rows
        ]

    # Live fallback — no precomputed data yet
    adj = _load_edges(duck)
    return compute_exposure_for_entity(adj, center_id)
