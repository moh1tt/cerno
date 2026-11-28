# SPDX-License-Identifier: AGPL-3.0-or-later
"""sync_news job: poll all NEWS_HEADLINES providers for tracked symbols, deduplicate
and persist to the document store (P2-01, NS-13)."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from cerno.news.store import save_news_items, save_social_posts
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import NewsRequest, SocialRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.storage import Storage
from cerno.storage.watched import watched_symbols

log = logging.getLogger(__name__)

DEFAULT_LOOKBACK = timedelta(hours=6)
"""On first run / after a gap, fetch the last 6 hours of news."""
POLL_LIMIT = 100
"""Max items per provider per symbol batch per run."""
MAX_SYMBOLS_PER_CALL = 10
"""Batch size for providers that accept multi-symbol news requests."""


async def fetch_news(
    layer: ProviderLayer,
    storage: Storage,
    since: datetime | None = None,
) -> tuple[int, int]:
    """Fetch news from all available providers; return (fetched, stored) counts."""
    if not layer.router.chain(Capability.NEWS_HEADLINES):
        return 0, 0

    now = datetime.now(UTC)
    effective_since = since or (now - DEFAULT_LOOKBACK)

    watched = await asyncio.to_thread(watched_symbols, storage)
    if not watched:
        return 0, 0

    # Batch symbols into groups for providers that support multi-symbol requests
    batches = [
        watched[i : i + MAX_SYMBOLS_PER_CALL]
        for i in range(0, len(watched), MAX_SYMBOLS_PER_CALL)
    ]

    fetched = stored = 0
    data_dir = storage.data_dir.root

    for batch in batches:
        req = NewsRequest(symbols=batch, since=effective_since, limit=POLL_LIMIT)
        try:
            routed = await layer.router.call(Capability.NEWS_HEADLINES, req)
            items = list(routed.data)
            fetched += len(items)
            n = await asyncio.to_thread(
                save_news_items, storage.duck, items, routed.provider, data_dir=data_dir
            )
            stored += n
        except MissingCapabilityError:
            break
        except AllProvidersFailedError:
            log.debug("All news providers failed for batch %s", batch)
        except Exception:
            log.exception("Error fetching news for %s", batch)

    return fetched, stored


async def fetch_social(
    layer: ProviderLayer,
    storage: Storage,
    since: datetime | None = None,
) -> int:
    """Fetch social mentions from Reddit/StockTwits for watched symbols."""
    if not layer.router.chain(Capability.SOCIAL_MENTIONS):
        return 0

    now = datetime.now(UTC)
    effective_since = since or (now - DEFAULT_LOOKBACK)
    watched = await asyncio.to_thread(watched_symbols, storage)
    stored = 0
    data_dir = storage.data_dir.root

    for sym in watched[:20]:  # cap per run; Reddit has rate limits
        req = SocialRequest(symbol=sym, since=effective_since, limit=50)
        try:
            routed = await layer.router.call(Capability.SOCIAL_MENTIONS, req)
            posts = list(routed.data)
            n = await asyncio.to_thread(
                save_social_posts, storage.duck, posts, routed.provider, sym, data_dir=data_dir
            )
            stored += n
        except (MissingCapabilityError, AllProvidersFailedError):
            break
        except Exception:
            log.exception("Error fetching social for %s", sym)

    return stored
