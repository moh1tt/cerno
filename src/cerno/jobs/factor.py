# SPDX-License-Identifier: AGPL-3.0-or-later
"""Factor computation job: wraps `cerno.quant.factors.compute_factors` for the scheduler."""

from __future__ import annotations

import asyncio
import logging

from cerno.quant import factors
from cerno.storage import Storage

log = logging.getLogger(__name__)


async def compute_factor_scores(storage: Storage) -> int:
    """Compute all factor scores for today and write to `factor_score`.
    Returns the number of rows written."""
    n = await asyncio.to_thread(factors.compute_factors, storage.duck)
    if n:
        log.info("Computed %d factor score rows", n)
    return n
