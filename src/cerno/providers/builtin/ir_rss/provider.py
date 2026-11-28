# SPDX-License-Identifier: AGPL-3.0-or-later
"""IR RSS provider (P2-01): press-release feeds from company IR sites.

No key required. Feed URLs are maintained in `data/rss_feeds.yaml`.
Parses RSS 2.0 and Atom 1.0 feeds.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import ClassVar

import httpx
import yaml
from pydantic import BaseModel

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

log = logging.getLogger(__name__)

_ATOM_NS = "http://www.w3.org/2005/Atom"
_MAX_ITEMS_PER_FEED = 20
_TIMEOUT = 15.0


def _load_feeds() -> dict[str, list[str]]:
    try:
        # Navigate from src/cerno/providers/builtin/ir_rss/ up to repo root
        feeds_file = Path(__file__).parents[5] / "data" / "rss_feeds.yaml"
        if not feeds_file.exists():
            return {}
        data = yaml.safe_load(feeds_file.read_text())
        return dict((data.get("feeds") or {}).items())
    except (OSError, ValueError, KeyError):
        log.warning("Could not load data/rss_feeds.yaml")
        return {}


class IrRssConfig(BaseModel):
    pass  # no key required


class IrRssProvider(Provider):
    id = "ir_rss"
    display_name = "IR RSS"
    homepage = "https://github.com/moh1tt/cerno"
    signup_url = ""
    terms_url = ""
    requires_key = False
    config_schema = IrRssConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(60, Window.MINUTE),)

    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.NEWS_HEADLINES: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=85,
            notes="Press releases direct from company IR RSS feeds (data/rss_feeds.yaml). No key.",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        self._ua = ctx.user_agent
        self._feeds = _load_feeds()

    async def healthcheck(self) -> Health:
        return Health(ok=bool(self._feeds), message=f"{len(self._feeds)} feeds loaded")

    async def news_headlines(self, req: NewsRequest) -> list[NewsItem]:
        symbols = [s.upper() for s in req.symbols] if req.symbols else list(self._feeds.keys())
        items: list[NewsItem] = []
        async with httpx.AsyncClient(headers={"User-Agent": self._ua}, timeout=_TIMEOUT) as client:
            for sym in symbols:
                for url in self._feeds.get(sym, []):
                    try:
                        resp = await client.get(url)
                        resp.raise_for_status()
                        parsed = _parse_feed(resp.text, sym)
                        items.extend(parsed)
                    except Exception as exc:
                        log.debug("IR RSS fetch failed %s: %s", url, exc)
        if req.since:
            items = [i for i in items if i.published_at >= req.since]
        items.sort(key=lambda i: i.published_at, reverse=True)
        return items[: req.limit]


def _parse_dt(s: str) -> datetime | None:
    s = s.strip()
    if not s:
        return None
    try:
        # RFC 2822 (RSS)
        dt = parsedate_to_datetime(s)
        return dt.astimezone(UTC)
    except (TypeError, ValueError):
        pass
    try:
        # ISO 8601 (Atom)
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (ValueError, TypeError):
        return None


def _parse_feed(xml_text: str, symbol: str) -> list[NewsItem]:
    try:
        root = ET.fromstring(xml_text)  # noqa: S314
    except ET.ParseError:
        return []

    items: list[NewsItem] = []
    tag = root.tag

    if "feed" in tag.lower() or tag == f"{{{_ATOM_NS}}}feed":
        # Atom
        for entry in root.findall(f"{{{_ATOM_NS}}}entry"):
            title_el = entry.find(f"{{{_ATOM_NS}}}title")
            link_el = entry.find(f"{{{_ATOM_NS}}}link")
            updated_el = (
                entry.find(f"{{{_ATOM_NS}}}updated") or entry.find(f"{{{_ATOM_NS}}}published")
            )
            summary_el = (
                entry.find(f"{{{_ATOM_NS}}}summary") or entry.find(f"{{{_ATOM_NS}}}content")
            )

            title = title_el.text if title_el is not None else ""
            url = link_el.get("href", "") if link_el is not None else ""
            dt_str = updated_el.text if updated_el is not None else ""
            dt = _parse_dt(dt_str or "")
            if not title or not url or not dt:
                continue
            items.append(
                NewsItem(
                    id=f"ir_rss:{symbol}:{url}",
                    title=title.strip(),
                    url=url,
                    published_at=dt,
                    source="IR RSS",
                    summary=(summary_el.text or "")[:500] if summary_el is not None else None,
                    symbols=[symbol],
                )
            )
    else:
        # RSS 2.0
        for item_el in root.findall(".//item"):
            title_el = item_el.find("title")
            link_el = item_el.find("link")
            pub_el = item_el.find("pubDate")
            desc_el = item_el.find("description")

            title = (title_el.text or "") if title_el is not None else ""
            url = (link_el.text or "") if link_el is not None else ""
            dt_str = (pub_el.text or "") if pub_el is not None else ""
            dt = _parse_dt(dt_str)
            if not title or not url or not dt:
                continue
            desc = (desc_el.text or "")[:500] if desc_el is not None else None
            items.append(
                NewsItem(
                    id=f"ir_rss:{symbol}:{url}",
                    title=title.strip(),
                    url=url,
                    published_at=dt,
                    source="IR RSS",
                    summary=desc,
                    symbols=[symbol],
                )
            )

    return items[:_MAX_ITEMS_PER_FEED]
