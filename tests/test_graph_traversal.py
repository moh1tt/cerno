# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unit tests for graph traversal and exposure engine (P3-03, RG-5)."""

from __future__ import annotations

from cerno.graph.traversal import (
    MIN_EXPOSURE,
    _Edge,
    compute_exposure_for_entity,
)


def _make_edge(eid: str, src: str, dst: str, etype: str = "SUPPLIES",
               weight: float = 1.0, conf: float = 1.0) -> _Edge:
    return _Edge(id=eid, src=src, dst=dst, type=etype, weight=weight, confidence=conf)


def _adj(edges: list[_Edge]) -> dict[str, list[_Edge]]:
    from collections import defaultdict
    adj: dict[str, list[_Edge]] = defaultdict(list)
    for e in edges:
        adj[e.src].append(e)
        adj[e.dst].append(e)
    return dict(adj)


# ---------------------------------------------------------------------------
# Tier-1 exposure
# ---------------------------------------------------------------------------

def test_tier1_direct_exposure() -> None:
    """Direct neighbor gets exposure = weight × confidence."""
    edges = [_make_edge("e1", "A", "B", weight=0.5, conf=0.9)]
    adj = _adj(edges)
    rows = compute_exposure_for_entity(adj, "A")
    assert len(rows) == 1
    assert rows[0].node_id == "B"
    assert rows[0].tier == 1
    assert abs(rows[0].exposure - 0.5 * 0.9) < 1e-9


def test_tier1_multiple_neighbors() -> None:
    edges = [
        _make_edge("e1", "A", "B", weight=0.6, conf=1.0),
        _make_edge("e2", "A", "C", weight=0.3, conf=0.8),
    ]
    adj = _adj(edges)
    rows = {r.node_id: r for r in compute_exposure_for_entity(adj, "A")}
    assert "B" in rows
    assert "C" in rows
    assert abs(rows["B"].exposure - 0.6) < 1e-9
    assert abs(rows["C"].exposure - 0.3 * 0.8) < 1e-9


# ---------------------------------------------------------------------------
# Tier-2 exposure
# ---------------------------------------------------------------------------

def test_tier2_path_exposure() -> None:
    """A → B → C gives tier-2 exposure for C: w_AB × c_AB × w_BC × c_BC."""
    edges = [
        _make_edge("e1", "A", "B", weight=0.5, conf=1.0),
        _make_edge("e2", "B", "C", weight=0.4, conf=0.9),
    ]
    adj = _adj(edges)
    rows = {r.node_id: r for r in compute_exposure_for_entity(adj, "A")}
    assert "B" in rows and rows["B"].tier == 1
    assert "C" in rows
    c = rows["C"]
    assert c.tier == 2
    expected = 0.5 * 1.0 * 0.4 * 0.9
    assert abs(c.exposure - expected) < 1e-9


def test_tier2_path_stored_correctly() -> None:
    edges = [
        _make_edge("e1", "A", "B", weight=0.5, conf=1.0),
        _make_edge("e2", "B", "C", weight=0.4, conf=0.9),
    ]
    adj = _adj(edges)
    rows = {r.node_id: r for r in compute_exposure_for_entity(adj, "A")}
    assert rows["C"].best_path == ["e1", "e2"]


# ---------------------------------------------------------------------------
# Tier-3 exposure
# ---------------------------------------------------------------------------

def test_tier3_max_depth() -> None:
    """A → B → C → D should produce tier-3 for D (capped at max_tier=3)."""
    edges = [
        _make_edge("e1", "A", "B", weight=0.8, conf=1.0),
        _make_edge("e2", "B", "C", weight=0.6, conf=1.0),
        _make_edge("e3", "C", "D", weight=0.5, conf=1.0),
    ]
    adj = _adj(edges)
    rows = {r.node_id: r for r in compute_exposure_for_entity(adj, "A")}
    assert "D" in rows
    assert rows["D"].tier == 3
    expected = 0.8 * 0.6 * 0.5
    assert abs(rows["D"].exposure - expected) < 1e-6


def test_tier4_not_returned() -> None:
    """With max_tier=3, 4-hop nodes must not appear."""
    edges = [
        _make_edge("e1", "A", "B"),
        _make_edge("e2", "B", "C"),
        _make_edge("e3", "C", "D"),
        _make_edge("e4", "D", "E"),  # 4th hop — should be pruned
    ]
    adj = _adj(edges)
    rows = {r.node_id: r for r in compute_exposure_for_entity(adj, "A")}
    assert "E" not in rows


# ---------------------------------------------------------------------------
# Pruning
# ---------------------------------------------------------------------------

def test_min_exposure_pruning() -> None:
    """Paths whose exposure falls below MIN_EXPOSURE are dropped."""
    # 0.001 × 0.001 = 1e-6 < MIN_EXPOSURE (0.005)
    edges = [
        _make_edge("e1", "A", "B", weight=0.1, conf=0.1),
        _make_edge("e2", "B", "C", weight=0.1, conf=0.1),
    ]
    adj = _adj(edges)
    rows = compute_exposure_for_entity(adj, "A")
    node_ids = {r.node_id for r in rows}
    # B: 0.1 × 0.1 = 0.01 ≥ MIN_EXPOSURE → present
    assert "B" in node_ids
    # C: 0.01 × 0.01 = 0.0001 < MIN_EXPOSURE → absent
    assert "C" not in node_ids


def test_no_cycles() -> None:
    """Center is never added as a result node; simple-path avoids revisiting."""
    edges = [
        _make_edge("e1", "A", "B"),
        _make_edge("e2", "B", "A"),  # back edge
    ]
    adj = _adj(edges)
    rows = compute_exposure_for_entity(adj, "A")
    assert all(r.node_id != "A" for r in rows)


# ---------------------------------------------------------------------------
# Non-chainable edges stop at tier-1
# ---------------------------------------------------------------------------

def test_competitor_edges_not_chained() -> None:
    """COMPETES_WITH edges must not be followed at tier-2+."""
    edges = [
        _make_edge("e1", "A", "B", etype="COMPETES_WITH"),
        _make_edge("e2", "B", "C", etype="SUPPLIES"),  # tier-2 through competitor → not followed
    ]
    adj = _adj(edges)
    rows = {r.node_id: r for r in compute_exposure_for_entity(adj, "A")}
    # A–B via COMPETES_WITH is tier-1 (all edge types at tier-1)
    assert "B" in rows
    # C should not appear because we can't chain beyond a COMPETES_WITH edge
    assert "C" not in rows
