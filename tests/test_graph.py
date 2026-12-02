# SPDX-License-Identifier: AGPL-3.0-or-later
"""Graph dataset, store, and API tests (P2-07, RG-1..RG-4)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.graph.dataset import DatasetError, edge_id, load_dataset
from cerno.graph.store import (
    dataset_stats,
    get_ego_graph,
    get_table,
    ingest_dataset,
    search_entities,
)
from cerno.storage import Storage, open_storage

# ---------------------------------------------------------------------------
# Shared test data
# ---------------------------------------------------------------------------

_E1 = "cik:0000000001"
_E2 = "cik:0000000002"
_E3 = "org:gamma"

_ENTITIES = [
    {"id": _E1, "name": "Alpha Corp", "kind": "issuer", "ticker": "ALPH", "country": "US"},
    {"id": _E2, "name": "Beta Corp", "kind": "issuer", "ticker": "BETA", "country": "US"},
    {"id": _E3, "name": "Gamma Private", "kind": "private", "ticker": None, "country": "DE"},
]

_EVIDENCE = {
    "url": "https://www.sec.gov/Archives/edgar/data/000001/test.htm",
    "quote": "Beta supplies Alpha with critical semiconductor components per annual filing",
    "form": "10-K",
    "filed": "2023-04-01",
}

_COMPETES_EV = {
    "url": "https://www.sec.gov/Archives/edgar/data/000002/comp.htm",
    "quote": "Alpha and Beta compete directly across the enterprise software segment market",
    "form": "10-K",
    "filed": "2023-04-01",
}


def _make_edges() -> list[dict]:
    return [
        {
            "id": edge_id(_E2, _E1, "SUPPLIES"),
            "src": _E2,
            "dst": _E1,
            "type": "SUPPLIES",
            "weight": 0.5,
            "weight_kind": "rev_share_src",
            "confidence": 0.9,
            "method": "disclosed",
            "valid_from": "2023-01-01",
            "valid_to": None,
            "last_verified_at": "2024-01-01",
            "note": "Beta → Alpha supply link",
            "evidence": [_EVIDENCE],
        },
        {
            "id": edge_id(_E1, _E2, "COMPETES_WITH"),
            "src": _E1,
            "dst": _E2,
            "type": "COMPETES_WITH",
            "weight": None,
            "weight_kind": None,
            "confidence": 0.75,
            "method": "disclosed",
            "valid_from": "2023-01-01",
            "valid_to": None,
            "last_verified_at": "2024-01-01",
            "note": None,
            "evidence": [_COMPETES_EV],
        },
    ]


def _write_dataset(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "entities.jsonl").write_text("\n".join(json.dumps(e) for e in _ENTITIES) + "\n")
    (d / "edges.jsonl").write_text("\n".join(json.dumps(e) for e in _make_edges()) + "\n")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def loaded_storage(tmp_path: Path) -> Iterator[Storage]:
    """Storage with minimal graph dataset already ingested."""
    d = tmp_path / "graph"
    _write_dataset(d)
    opened = open_storage(DataDir(tmp_path / "data"))
    ingest_dataset(opened.duck, d)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        yield tc


@pytest.fixture
def graph_client(tmp_path: Path) -> Iterator[TestClient]:
    """TestClient with graph dataset pre-loaded."""
    d = tmp_path / "graph"
    _write_dataset(d)
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        # ingest after the app starts so the DuckDB tables exist
        from cerno.graph.store import ingest_dataset as _ingest

        _ingest(tc.app.state.storage.duck, d)  # type: ignore[union-attr]
        yield tc


# ---------------------------------------------------------------------------
# dataset.py tests
# ---------------------------------------------------------------------------


def test_edge_id_stable() -> None:
    eid = edge_id(_E1, _E2, "SUPPLIES")
    assert eid.startswith("e_")
    assert len(eid) == 14  # "e_" + 12 hex chars


def test_edge_id_undirected_symmetric() -> None:
    eid_a = edge_id(_E1, _E2, "COMPETES_WITH")
    eid_b = edge_id(_E2, _E1, "COMPETES_WITH")
    assert eid_a == eid_b


def test_edge_id_directed_asymmetric() -> None:
    eid_fwd = edge_id(_E1, _E2, "SUPPLIES")
    eid_rev = edge_id(_E2, _E1, "SUPPLIES")
    assert eid_fwd != eid_rev


def test_load_dataset_valid(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    entities, edges = load_dataset(d)
    assert len(entities) == 3
    assert len(edges) == 2
    assert _E1 in entities


def test_load_dataset_unknown_entity(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    bad_edge = {
        "id": edge_id("cik:0000000099", _E1, "SUPPLIES"),
        "src": "cik:0000000099",
        "dst": _E1,
        "type": "SUPPLIES",
        "weight": None,
        "weight_kind": None,
        "confidence": 0.8,
        "method": "disclosed",
        "valid_from": "2023-01-01",
        "valid_to": None,
        "last_verified_at": "2024-01-01",
        "note": None,
        "evidence": [_EVIDENCE],
    }
    (d / "edges.jsonl").write_text(json.dumps(bad_edge) + "\n")
    with pytest.raises(DatasetError, match="unknown entity"):
        load_dataset(d)


def test_load_dataset_self_loop(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    bad = {
        "id": edge_id(_E1, _E1, "SUPPLIES"),
        "src": _E1,
        "dst": _E1,
        "type": "SUPPLIES",
        "weight": None,
        "weight_kind": None,
        "confidence": 0.8,
        "method": "disclosed",
        "valid_from": "2023-01-01",
        "valid_to": None,
        "last_verified_at": "2024-01-01",
        "note": None,
        "evidence": [_EVIDENCE],
    }
    (d / "edges.jsonl").write_text(json.dumps(bad) + "\n")
    with pytest.raises(DatasetError, match="self-loop"):
        load_dataset(d)


def test_load_dataset_bad_edge_id(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    edges = _make_edges()
    edges[0]["id"] = "e_wrongidwrong"
    (d / "edges.jsonl").write_text("\n".join(json.dumps(e) for e in edges) + "\n")
    with pytest.raises(DatasetError, match="id should be"):
        load_dataset(d)


def test_load_dataset_duplicate_edge(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    edges = _make_edges()
    edges.append(edges[0])  # duplicate
    (d / "edges.jsonl").write_text("\n".join(json.dumps(e) for e in edges) + "\n")
    with pytest.raises(DatasetError, match="duplicate edge"):
        load_dataset(d)


def test_load_dataset_bad_evidence_url(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    edges = _make_edges()
    edges[0]["evidence"] = [{**_EVIDENCE, "url": "https://example.com/file.htm"}]
    (d / "edges.jsonl").write_text("\n".join(json.dumps(e) for e in edges) + "\n")
    with pytest.raises(ValidationError):
        load_dataset(d)


def test_load_dataset_confidence_range(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    edges = _make_edges()
    edges[0]["method"] = "inferred_statistical"
    edges[0]["confidence"] = 0.9  # out of 0.2-0.5 range
    (d / "edges.jsonl").write_text("\n".join(json.dumps(e) for e in edges) + "\n")
    with pytest.raises(DatasetError, match="confidence"):
        load_dataset(d)


# ---------------------------------------------------------------------------
# store.py tests
# ---------------------------------------------------------------------------


def test_ingest_returns_counts(loaded_storage: Storage) -> None:
    stats = dataset_stats(loaded_storage.duck)
    assert stats["entities"] == 3
    assert stats["edges"] == 2


def test_ingest_missing_dir(storage: Storage, tmp_path: Path) -> None:
    n, m = ingest_dataset(storage.duck, tmp_path / "nonexistent")
    assert (n, m) == (0, 0)


def test_ingest_idempotent(tmp_path: Path) -> None:
    d = tmp_path / "graph"
    _write_dataset(d)
    opened = open_storage(DataDir(tmp_path / "data"))
    try:
        ingest_dataset(opened.duck, d)
        ingest_dataset(opened.duck, d)
        stats = dataset_stats(opened.duck)
        assert stats["entities"] == 3  # no duplicates after re-ingest
    finally:
        opened.close()


def test_ego_graph_by_ticker(loaded_storage: Storage) -> None:
    ego = get_ego_graph(loaded_storage.duck, "ALPH")
    assert ego is not None
    assert ego.center.id == _E1
    assert len(ego.edges) == 2  # SUPPLIES + COMPETES_WITH


def test_ego_graph_by_id(loaded_storage: Storage) -> None:
    ego = get_ego_graph(loaded_storage.duck, _E2)
    assert ego is not None
    assert ego.center.id == _E2


def test_ego_graph_direction_downstream(loaded_storage: Storage) -> None:
    # E2 SUPPLIES E1; E2 is downstream of nobody in supplies; it IS a supplier (src)
    ego = get_ego_graph(loaded_storage.duck, "BETA", direction="downstream")
    assert ego is not None
    assert any(e.type == "SUPPLIES" for e in ego.edges)


def test_ego_graph_direction_upstream(loaded_storage: Storage) -> None:
    # E1 is destination of SUPPLIES; asking upstream from E1 should find the edge
    ego = get_ego_graph(loaded_storage.duck, "ALPH", direction="upstream")
    assert ego is not None
    assert any(e.type == "SUPPLIES" for e in ego.edges)


def test_ego_graph_type_filter(loaded_storage: Storage) -> None:
    ego = get_ego_graph(loaded_storage.duck, "ALPH", edge_types=["SUPPLIES"])
    assert ego is not None
    assert all(e.type == "SUPPLIES" for e in ego.edges)


def test_ego_graph_evidence_attached(loaded_storage: Storage) -> None:
    ego = get_ego_graph(loaded_storage.duck, "BETA")
    assert ego is not None
    supply_edges = [e for e in ego.edges if e.type == "SUPPLIES"]
    assert supply_edges
    assert supply_edges[0].evidence


def test_ego_graph_not_found(loaded_storage: Storage) -> None:
    assert get_ego_graph(loaded_storage.duck, "XXXX") is None


def test_get_table_returns_rows(loaded_storage: Storage) -> None:
    rows = get_table(loaded_storage.duck, "ALPH")
    assert len(rows) >= 1
    for row in rows:
        assert row.entity.id != _E1  # counterparties only


def test_get_table_sort_by_weight(loaded_storage: Storage) -> None:
    rows = get_table(loaded_storage.duck, "ALPH", sort_by="weight", sort_desc=True)
    weights = [r.weight for r in rows if r.weight is not None]
    assert weights == sorted(weights, reverse=True)


def test_get_table_sort_fallback(loaded_storage: Storage) -> None:
    rows = get_table(loaded_storage.duck, "ALPH", sort_by="bad_field")
    assert isinstance(rows, list)  # doesn't crash


def test_get_table_not_found(loaded_storage: Storage) -> None:
    assert get_table(loaded_storage.duck, "XXXX") == []


def test_search_by_name(loaded_storage: Storage) -> None:
    results = search_entities(loaded_storage.duck, "alpha")
    assert any(r.id == _E1 for r in results)


def test_search_by_ticker(loaded_storage: Storage) -> None:
    results = search_entities(loaded_storage.duck, "BETA")
    assert any(r.id == _E2 for r in results)


def test_search_empty_query(loaded_storage: Storage) -> None:
    assert search_entities(loaded_storage.duck, "") == []


def test_search_limit(loaded_storage: Storage) -> None:
    results = search_entities(loaded_storage.duck, "a", limit=1)
    assert len(results) <= 1


# ---------------------------------------------------------------------------
# API tests
# ---------------------------------------------------------------------------


def test_api_stats_empty(client: TestClient) -> None:
    r = client.get("/api/v1/graph/stats")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["entities"] == 0
    assert data["edges"] == 0


def test_api_stats_loaded(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/stats")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["entities"] == 3
    assert data["edges"] == 2


def test_api_search_match(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/search", params={"q": "alpha"})
    assert r.status_code == 200
    entities = r.json()["data"]["entities"]
    assert any(e["ticker"] == "ALPH" for e in entities)


def test_api_search_empty_q(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/search", params={"q": ""})
    assert r.status_code == 200
    assert r.json()["data"]["entities"] == []


def test_api_ego_by_ticker(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/ego/ALPH")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["center"]["id"] == _E1
    assert len(body["edges"]) == 2


def test_api_ego_not_found(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/ego/XXXX")
    assert r.status_code == 404


def test_api_ego_type_filter(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/ego/ALPH", params={"types": "SUPPLIES"})
    assert r.status_code == 200
    for edge in r.json()["data"]["edges"]:
        assert edge["type"] == "SUPPLIES"


def test_api_table_rows(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/table/ALPH")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["total"] >= 1
    assert all(row["entity"]["id"] != _E1 for row in body["rows"])


def test_api_table_not_found(graph_client: TestClient) -> None:
    r = graph_client.get("/api/v1/graph/table/XXXX")
    assert r.status_code == 200
    assert r.json()["data"]["total"] == 0


# ---------------------------------------------------------------------------
# Real seed dataset smoke test
# ---------------------------------------------------------------------------


def test_real_dataset_loads(tmp_path: Path) -> None:
    """Smoke test: the committed seed dataset passes load_dataset validation."""
    repo_root = Path(__file__).parent.parent
    dataset_dir = repo_root / "data" / "graph"
    if not (dataset_dir / "entities.jsonl").exists():
        pytest.skip("seed dataset not present")
    entities, edges = load_dataset(dataset_dir)
    assert len(entities) >= 10
    assert len(edges) >= 10
    for edge in edges:
        assert edge.evidence  # every edge must have evidence
