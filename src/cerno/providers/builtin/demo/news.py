# SPDX-License-Identifier: AGPL-3.0-or-later
"""Handwritten demo news (`data/demo/news/*.jsonl`), time-shifted to "now".

Items are fictional samples about real companies, written to exercise the news feed,
entity-level sentiment (one item can be +AMD / -NVDA) and event types. They are
attributed to "Demo Wire" and link to the reserved `.invalid` domain so they can't be
mistaken for real reporting. Content rules are in `data/demo/news/README.md`.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from cerno.plugin_sdk.schemas import NewsItem

SOURCE = "Demo Wire"
URL = "https://demo.cerno.invalid/news/{id}"
EVENTS = frozenset(
    {
        "analyst_downgrade", "analyst_upgrade", "buyback", "capacity_expansion", "capex",
        "capital_markets", "capital_return", "commodity", "competition", "consumer_spending",
        "content", "contract_win", "cost_cutting", "credit", "customer_win", "delivery_numbers",
        "dividend_change", "earnings_beat", "earnings_miss", "guidance_cut", "guidance_raise",
        "leasing", "logistics", "m_and_a", "macro", "market_share", "market_wide", "membership",
        "menu", "order_intake", "partnership", "pipeline", "policy", "price_target_change",
        "pricing", "product_launch", "production", "rates", "regulatory_neutral", "services",
        "subscriber_growth", "supply_chain", "supply_disruption",
    }
)  # fmt: skip


class DemoNews(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^n\d{3,}$")
    hours_ago: float = Field(ge=0, le=24 * 60)
    event: str
    title: str = Field(min_length=10, max_length=160)
    summary: str = Field(min_length=10, max_length=300)
    entities: dict[str, float] = Field(description="symbol → entity-level sentiment in [-1, 1]")

    def item(self, now: datetime, focus: Sequence[str] = ()) -> NewsItem:
        """As a `NewsItem`; sentiment is for the first focus symbol mentioned, else the mean."""
        scored = [self.entities[s] for s in focus if s in self.entities]
        values = list(self.entities.values())
        sentiment = scored[0] if scored else (sum(values) / len(values) if values else None)
        return NewsItem(
            id=f"demo-{self.id}",
            title=self.title,
            url=URL.format(id=self.id),
            published_at=now - timedelta(hours=self.hours_ago),
            source=SOURCE,
            summary=self.summary,
            symbols=sorted(self.entities),
            provider_sentiment=None if sentiment is None else round(sentiment, 3),
        )


def load_news(root: Path) -> list[DemoNews]:
    items: list[DemoNews] = []
    for path in sorted(root.glob("*.jsonl")):
        for line in path.read_text("utf-8").splitlines():
            if line.strip():
                items.append(DemoNews.model_validate(json.loads(line)))
    return items
