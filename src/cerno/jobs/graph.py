# SPDX-License-Identifier: AGPL-3.0-or-later
"""Graph dataset ingest job (P2-07, RG-1)."""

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
