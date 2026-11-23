# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starter lists offered by the setup wizard (design system §5.9, step 3).

Plain ticker lists — not recommendations. P1-08 turns the ones the user picked into
local watchlists. Keep each list short enough to stream on free tiers (≤ 25 symbols).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StarterList:
    id: str
    name: str
    description: str
    tickers: tuple[str, ...]


STARTER_LISTS: tuple[StarterList, ...] = (
    StarterList(
        id="mega_cap_tech",
        name="Mega-cap tech",
        description="The largest US technology and platform companies.",
        tickers=("AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "AVGO", "TSLA", "ORCL", "CRM"),
    ),
    StarterList(
        id="dividend_aristocrats",
        name="Dividend aristocrats",
        description="Long records of raising dividends every year (a sample, not the index).",
        tickers=("KO", "PG", "JNJ", "PEP", "MMM", "WMT", "MCD", "CL", "ABT", "XOM", "CVX", "LOW"),
    ),
    StarterList(
        id="ai_supply_chain",
        name="AI supply chain",
        description="Chips, foundry, equipment, memory and networking behind AI data centres.",
        tickers=(
            "NVDA",
            "TSM",
            "ASML",
            "AMAT",
            "LRCX",
            "KLAC",
            "MU",
            "AVGO",
            "AMD",
            "ANET",
            "SMCI",
            "VRT",
        ),
    ),
)

BY_ID = {s.id: s for s in STARTER_LISTS}
