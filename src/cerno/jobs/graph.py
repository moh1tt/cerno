# SPDX-License-Identifier: AGPL-3.0-or-later
"""Graph dataset ingest and exposure precompute jobs (P2-07/P3-03, RG-1..RG-9)."""

from __future__ import annotations

import asyncio

from cerno.storage import Storage


async def run_ingest_graph(storage: Storage) -> str:
    from cerno.graph.store import ingest_dataset

    dataset_dir = storage.data_dir.root / ".." / "data" / "graph"
    n_entities, n_edges = await asyncio.to_thread(
        ingest_dataset, storage.duck, dataset_dir.resolve()
    )
    if n_entities == 0:
        return "Graph dataset not found — skipped"
    return f"Loaded {n_entities} entities, {n_edges} edges"


async def run_compute_graph_exposure(storage: Storage) -> str:
    """Precompute tier-2/3 exposure for every entity in the graph."""
    from cerno.graph.traversal import precompute_all_exposures

    with storage.duck.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM graph_entity")
        row = cur.fetchone()
    if not row or not row[0]:
        return "Graph dataset empty — skipped"

    n_rows = await asyncio.to_thread(precompute_all_exposures, storage.duck)
    return f"Precomputed exposure for {n_rows} entity-pairs"
