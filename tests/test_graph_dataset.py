# SPDX-License-Identifier: AGPL-3.0-or-later
"""Relationship dataset format and the bundled demo graph subset."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from cerno.graph.dataset import DatasetError, edge_id, load_dataset, verify_evidence
from cerno.providers.builtin.demo.store import default_data_dir
from cerno.providers.builtin.demo.universe import TICKERS

DEMO_GRAPH = default_data_dir() / "graph"
URL = "https://www.sec.gov/Archives/edgar/data/1/0001/x.htm"


def test_demo_graph_is_valid_and_connected() -> None:
    entities, edges = load_dataset(DEMO_GRAPH)
    tickers = {e.ticker for e in entities.values() if e.ticker}
    assert set(TICKERS) <= tickers  # every demo ticker is a node
    assert all(ev.url.startswith("https://www.sec.gov/") for e in edges for ev in e.evidence)
    by_ticker = {e.ticker: e.id for e in entities.values() if e.ticker}
    suppliers_of = {}
    for e in edges:
        if e.type == "SUPPLIES":
            suppliers_of.setdefault(e.dst, set()).add(e.src)
    nvda, tsm, asml = by_ticker["NVDA"], by_ticker["TSM"], by_ticker["ASML"]
    assert tsm in suppliers_of[nvda] and asml in suppliers_of[tsm]  # tier-2 path to NVDA
    assert len(suppliers_of[nvda]) >= 5


def _write(root: Path, entities: list[dict[str, Any]], edges: list[dict[str, Any]]) -> Path:
    root.mkdir(exist_ok=True)
    for name, rows in (("entities", entities), ("edges", edges)):
        (root / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return root


ENTITIES = [
    {"id": "cik:0000000001", "name": "A Corp", "kind": "issuer", "ticker": "A"},
    {"id": "org:b-co", "name": "B Co", "kind": "private"},
]


def _edge(**kw: Any) -> dict[str, Any]:
    src, dst, typ = (
        kw.get("src", "org:b-co"),
        kw.get("dst", "cik:0000000001"),
        kw.get("type", "SUPPLIES"),
    )
    base = {
        "id": edge_id(src, dst, typ), "src": src, "dst": dst, "type": typ, "confidence": 0.9,
        "method": "disclosed", "valid_from": "2026-01-01", "last_verified_at": "2026-11-20",
        "evidence": [{"url": URL, "quote": "B Co supplies our main components.", "form": "10-K",
                      "filed": "2026-01-01"}],
    }  # fmt: skip
    return base | kw


def test_valid_minimal_dataset(tmp_path: Path) -> None:
    entities, edges = load_dataset(_write(tmp_path, ENTITIES, [_edge()]))
    assert len(entities) == 2 and edges[0].type == "SUPPLIES"


def test_undirected_ids_ignore_direction() -> None:
    a, b = "cik:0000000001", "org:b-co"
    assert edge_id(a, b, "COMPETES_WITH") == edge_id(b, a, "COMPETES_WITH")
    assert edge_id(a, b, "SUPPLIES") != edge_id(b, a, "SUPPLIES")


@pytest.mark.parametrize(
    ("edges", "match"),
    [
        ([_edge(dst="org:nobody")], "unknown entity"),
        ([_edge(), _edge()], "duplicate edge"),
        ([_edge(id="e_wrong")], "id should be"),
        ([_edge(method="inferred_statistical")], "confidence"),
        ([_edge(weight=0.2)], "weight and weight_kind"),
        (
            [_edge(src="org:b-co", dst="org:b-co", id=edge_id("org:b-co", "org:b-co", "SUPPLIES"))],
            "self-loop",
        ),
    ],
)
def test_dataset_rules(tmp_path: Path, edges: list[dict[str, Any]], match: str) -> None:
    with pytest.raises(DatasetError, match=match):
        load_dataset(_write(tmp_path, ENTITIES, edges))


def test_evidence_must_be_from_sec(tmp_path: Path) -> None:
    bad = _edge()
    bad["evidence"][0]["url"] = "https://blog.example.com/post"
    with pytest.raises(ValidationError, match="evidence must link"):
        load_dataset(_write(tmp_path, ENTITIES, [bad]))


async def test_verify_evidence_reports_missing_quotes(tmp_path: Path) -> None:
    other = _edge(type="PARTNERS_WITH", id=edge_id("org:b-co", "cik:0000000001", "PARTNERS_WITH"))
    other["evidence"][0]["url"] = URL + "?missing"
    _, edges = load_dataset(_write(tmp_path, ENTITIES, [_edge(), other]))
    pages = {URL: "<p>Intro.  B Co supplies   our main components. More.</p>"}
    fetched: list[str] = []

    async def fetch(url: str) -> str:
        fetched.append(url)
        if url not in pages:
            raise OSError("gone")
        return pages[url]

    assert await verify_evidence(edges, fetch) == [
        f"{edges[1].id}: cannot fetch {URL}?missing: OSError"
    ]
    pages[URL] = "something else"
    problems = await verify_evidence(edges[:1], fetch)
    assert len(problems) == 1 and "quote not found" in problems[0]
