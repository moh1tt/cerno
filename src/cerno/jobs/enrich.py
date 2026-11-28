# SPDX-License-Identifier: AGPL-3.0-or-later
"""enrich_docs job: apply lexicon sentiment to new documents (P2-02, NS-2/3)."""

from __future__ import annotations

import asyncio
import logging

from cerno.news import enrichment
from cerno.storage import Storage

log = logging.getLogger(__name__)


async def enrich_new_docs(storage: Storage) -> int:
    """Enrich up to 200 pending documents per run. Returns count enriched."""
    n = await asyncio.to_thread(enrichment.enrich_pending, storage.duck)
    if n:
        log.info("Enriched %d documents (lexicon tier)", n)
    return n
