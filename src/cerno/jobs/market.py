# SPDX-License-Identifier: AGPL-3.0-or-later
"""Market breadth and factor long-short return jobs (P2-04, SM-20/SM-30)."""

from __future__ import annotations

import asyncio
import logging

from cerno.quant.market import compute_breadth, compute_factor_returns
from cerno.storage import Storage

log = logging.getLogger(__name__)


async def run_compute_breadth(storage: Storage) -> str:
    """Compute breadth metrics (% above 50/200 DMA, A/D line) and store snapshot."""
    await asyncio.to_thread(compute_breadth, storage.duck)
    return "breadth snapshot stored"


async def run_compute_factor_returns(storage: Storage) -> str:
    """Compute daily long-short factor returns from factor_score and store in factor_return."""
    await asyncio.to_thread(compute_factor_returns, storage.duck)
    return "factor returns stored"
