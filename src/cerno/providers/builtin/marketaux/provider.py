# SPDX-License-Identifier: AGPL-3.0-or-later
"""Marketaux news provider (P2-01): free key, 100 req/day.

Returns entity-tagged news with provider-side sentiment scores (-1..1).
Docs: https://www.marketaux.com/documentation
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    Provider,
    ProviderContext,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import NewsItem, NewsRequest
from cerno.providers.builtin._rest import RateGate, RestClient

log = logging.getLogger(__name__)

API = "https://api.marketaux.com/v1"
NEWS_LOOKBACK = timedelta(days=1)
MAX_PAGE_SIZE = 10


class MarketauxConfig(BaseModel):
    api_key: SecretStr  # MARKETAUX_API_KEY


class MarketauxProvider(Provider):
    id = "marketaux"
    display_name = "Marketaux"
    homepage = "https://www.marketaux.com"
    signup_url = "https://app.marketaux.com/register"
    terms_url = "https://www.marketaux.com/terms"
    requires_key = True
    config_schema = MarketauxConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(100, Window.DAY),)

    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.NEWS_HEADLINES: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=70,
            notes="Entity-tagged, with provider-side sentiment. Free: 100 req/day.",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        assert isinstance(config, MarketauxConfig)
        self._api = RestClient(
            name="marketaux",
            base_url=API,
            ctx=ctx,
            limits=self.rate_limits,
            gate=RateGate(self.rate_limits),
            params={"api_token": config.api_key.get_secret_value()},
        )

    async def healthcheck(self) -> Health:
        try:
            await self._api.get_json("news/all", {"symbols": "AAPL", "limit": 1})
            return Health(ok=True)
        except Exception as exc:
            return Health(ok=False, message=str(exc))

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        params: dict[str, Any] = {
            "limit": min(req.limit, MAX_PAGE_SIZE),
            "language": "en",
        }
        if req.symbols:
            params["symbols"] = ",".join(req.symbols[:20])
        if req.since:
            params["published_after"] = req.since.strftime("%Y-%m-%dT%H:%M")
        else:
            params["published_after"] = (
                self.ctx.clock.now() - NEWS_LOOKBACK
            ).strftime("%Y-%m-%dT%H:%M")

        raw = await self._api.get_json("news/all", params)
        items = _parse(raw)
        if req.since:
            items = [i for i in items if i.published_at >= req.since]
        return items[: req.limit]


def _parse(raw: Any) -> list[NewsItem]:
    if not isinstance(raw, dict):
        return []
    items: list[NewsItem] = []
    for art in raw.get("data") or []:
        try:
            published_str = art.get("published_at", "")
            if not published_str:
                continue
            # Marketaux returns ISO 8601 with or without 'Z'
            if published_str.endswith("Z"):
                published_str = published_str[:-1] + "+00:00"
            published_at = datetime.fromisoformat(published_str)
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=UTC)

            symbols = [
                e["symbol"] for e in (art.get("entities") or []) if e.get("symbol")
            ]
            # Aggregate entity-level sentiment (mean of scores)
            sentiments = [
                float(e["sentiment_score"])
                for e in (art.get("entities") or [])
                if e.get("sentiment_score") is not None
            ]
            sentiment = sum(sentiments) / len(sentiments) if sentiments else None

            items.append(
                NewsItem(
                    id=str(art.get("uuid", art.get("url", ""))),
                    title=str(art.get("title", "")),
                    url=str(art.get("url", "")),
                    published_at=published_at,
                    source=art.get("source"),
                    summary=art.get("description") or art.get("snippet"),
                    symbols=symbols,
                    provider_sentiment=(
                        max(-1.0, min(1.0, sentiment)) if sentiment is not None else None
                    ),
                )
            )
        except Exception:
            log.debug("Skipping malformed Marketaux article", exc_info=True)
            continue
    return items
