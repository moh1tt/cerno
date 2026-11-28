# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alert evaluation job body (P2-06, AL-5)."""

from __future__ import annotations

import asyncio

from cerno.storage import Storage


async def run_evaluate_alerts(storage: Storage) -> str:
    from cerno.alerts.engine import AlertEngine

    engine = AlertEngine(storage)
    n = await asyncio.to_thread(engine.evaluate_all)
    return f"{n:,} alert event{'s' if n != 1 else ''} fired"
