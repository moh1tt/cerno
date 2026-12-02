# SPDX-License-Identifier: AGPL-3.0-or-later
"""Factor computation job: wraps `cerno.quant.factors.compute_factors` for the scheduler."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import date, timedelta

from cerno.quant import factors
from cerno.storage import Storage

log = logging.getLogger(__name__)

_BACKFILL_YEARS = 5  # only backfill the most recent N years of bar history
_THROTTLE_SECS = 0.05  # sleep between dates to avoid pegging all CPU cores


async def compute_factor_scores(storage: Storage) -> int:
    """Compute all factor scores for today and write to `factor_score`.
    Returns the number of rows written."""
    n = await asyncio.to_thread(factors.compute_factors, storage.duck)
    if n:
        log.info("Computed %d factor score rows", n)
    return n


async def backfill_factor_scores(
    storage: Storage,
) -> AsyncIterator[tuple[int, int, date]]:
    """Yield (done, total, current_date) for each missing date in the last 5 years.

    Caps at _BACKFILL_YEARS of bar history (sufficient for IC analysis) and
    sleeps _THROTTLE_SECS between dates to avoid pegging all CPU cores.
    """
    cutoff = date.today() - timedelta(days=_BACKFILL_YEARS * 365)

    with storage.duck.cursor() as cur:
        bar_dates: list[date] = [
            r[0]
            for r in cur.execute(
                "SELECT DISTINCT date FROM bar_1d WHERE date >= ? ORDER BY date",
                [cutoff],
            ).fetchall()
        ]

    with storage.duck.cursor() as cur:
        done_dates: set[date] = {
            r[0]
            for r in cur.execute(
                "SELECT DISTINCT date FROM factor_score WHERE date >= ?", [cutoff]
            ).fetchall()
        }

    missing = [d for d in bar_dates if d not in done_dates]
    total = len(missing)
    log.info(
        "Backfilling factor scores: %d dates missing (last %d years, since %s)",
        total,
        _BACKFILL_YEARS,
        cutoff,
    )

    for i, as_of in enumerate(missing):
        await asyncio.to_thread(factors.compute_factors, storage.duck, as_of, price_only=True)
        yield (i + 1, total, as_of)
        await asyncio.sleep(_THROTTLE_SECS)

    log.info("Backfill complete: %d dates processed", total)
