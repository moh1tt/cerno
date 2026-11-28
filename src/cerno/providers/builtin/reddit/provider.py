# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reddit provider (P2-01): social mentions from finance subreddits.

Non-commercial use only (personal OAuth app). OAuth 2 client-credentials flow:
POST https://www.reddit.com/api/v1/access_token with Basic auth.
Docs: https://www.reddit.com/dev/api/

Keys: REDDIT_CLIENT_ID + REDDIT_CLIENT_SECRET (optional; falls back to public read-only
when absent but public API rate limits are very tight).
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import httpx
from pydantic import BaseModel, SecretStr

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    Provider,
    ProviderContext,
    ProviderError,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import SocialPost, SocialRequest

log = logging.getLogger(__name__)

SUBREDDITS = ["stocks", "investing", "wallstreetbets", "SecurityAnalysis"]
API = "https://oauth.reddit.com"
TOKEN_URL = "https://www.reddit.com/api/v1/access_token"  # noqa: S105
MAX_POSTS = 25
MAX_LOOKBACK = timedelta(days=7)


class RedditConfig(BaseModel):
    client_id: SecretStr
    client_secret: SecretStr


class RedditProvider(Provider):
    id = "reddit"
    display_name = "Reddit"
    homepage = "https://www.reddit.com/r/stocks"
    signup_url = "https://www.reddit.com/prefs/apps"
    terms_url = "https://www.redditinc.com/policies/user-agreement"
    requires_key = True
    config_schema = RedditConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(60, Window.MINUTE),)

    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.SOCIAL_MENTIONS: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=65,
            notes="Posts from r/stocks, r/investing, r/wallstreetbets, r/SecurityAnalysis.",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        assert isinstance(config, RedditConfig)
        self._client_id = config.client_id.get_secret_value()
        self._client_secret = config.client_secret.get_secret_value()
        self._user_agent = ctx.user_agent
        self._token: str | None = None
        self._token_expires: datetime = datetime.min.replace(tzinfo=UTC)

    async def _bearer(self) -> str:
        now = datetime.now(UTC)
        if self._token and now < self._token_expires:
            return self._token
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(self._client_id, self._client_secret),
                headers={"User-Agent": self._user_agent},
                timeout=10,
            )
        if resp.status_code != 200:
            raise ProviderError(f"Reddit token error: {resp.status_code}")
        data = resp.json()
        self._token = str(data["access_token"])
        self._token_expires = now + timedelta(seconds=int(data.get("expires_in", 3600)) - 60)
        return self._token

    async def _search(self, query: str, subreddit: str) -> list[Any]:
        token = await self._bearer()
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{API}/r/{subreddit}/search",
                params={"q": query, "sort": "new", "t": "week", "limit": MAX_POSTS, "type": "link"},
                headers={"Authorization": f"Bearer {token}", "User-Agent": self._user_agent},
                timeout=15,
            )
        if resp.status_code != 200:
            raise ProviderError(f"Reddit search error: {resp.status_code}")
        payload: Any = resp.json()
        return list(payload.get("data", {}).get("children", []))

    async def healthcheck(self) -> Health:
        try:
            await self._bearer()
            return Health(ok=True)
        except Exception as exc:
            return Health(ok=False, message=str(exc))

    async def social_mentions(self, req: SocialRequest) -> list[SocialPost]:
        sym = req.symbol.upper()
        # search for $SYMBOL cashtag and plain SYMBOL
        query = f"${sym} OR {sym}"
        posts: list[SocialPost] = []
        for sub in SUBREDDITS:
            try:
                children = await self._search(query, sub)
            except ProviderError as exc:
                log.warning("Reddit search failed for %s/%s: %s", sub, sym, exc)
                continue
            for child in children:
                data = child.get("data", {})
                try:
                    created_utc = float(data.get("created_utc", 0))
                    created_at = datetime.fromtimestamp(created_utc, tz=UTC)
                    if req.since and created_at < req.since:
                        continue
                    text = f"{data.get('title', '')} {data.get('selftext', '')}".strip()
                    if not _mentions_ticker(text, sym):
                        continue
                    post_id = str(data.get("id", data.get("url", "")))
                    posts.append(
                        SocialPost(
                            id=f"reddit:{post_id}",
                            platform="reddit",
                            created_at=created_at,
                            text=text[:2000],
                            url=f"https://reddit.com{data.get('permalink', '')}",
                            score=float(data.get("score", 0)),
                        )
                    )
                except Exception:
                    log.debug("Skipping malformed Reddit post", exc_info=True)
                    continue
        posts.sort(key=lambda p: p.created_at, reverse=True)
        return posts[: req.limit]


def _mentions_ticker(text: str, symbol: str) -> bool:
    """True if text contains the ticker as a cashtag, all-caps word, or $SYM."""
    cashtag = rf"(?:^|[\s(])\${re.escape(symbol)}(?:[\s,.\)]|$)"
    plain = rf"(?:^|[\s(]){re.escape(symbol)}(?:[\s,.\)]|$)"
    pattern = rf"{cashtag}|{plain}"
    return bool(re.search(pattern, text))
