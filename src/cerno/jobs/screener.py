# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screener job: nightly refresh of the wide screen_row table (P2-05, SC-6)."""

from __future__ import annotations

import asyncio

from cerno.quant.screener import refresh_screen_table
from cerno.storage import Storage


async def run_refresh_screener(storage: Storage) -> str:
    n = await asyncio.to_thread(refresh_screen_table, storage.duck)
    return f"{n:,} securities in screen table"
