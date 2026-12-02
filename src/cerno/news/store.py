# SPDX-License-Identifier: AGPL-3.0-or-later
"""News / document store: deduplicated ingestion and retrieval (P2-01, NS-13)."""

from __future__ import annotations

import gzip
import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from cerno.plugin_sdk.schemas import NewsItem, SocialPost
from cerno.storage.duck import DuckDB

from .simhash import DUPLICATE_THRESHOLD, hamming, simhash

log = logging.getLogger(__name__)

DocType = Literal["news", "rss", "social", "8k"]

# How far back to scan for near-duplicates (keeps the dedup window cheap)
_DEDUP_WINDOW_HOURS = 72


@dataclass(frozen=True, slots=True)
class StoredDoc:
    id: str
    type: DocType
    provider: str
    url: str
    title: str
    summary: str | None
    published_at: datetime
    ingested_at: datetime
    symbols: list[str]


@dataclass(frozen=True, slots=True)
class StoredDocEnriched(StoredDoc):
    """StoredDoc with optional lexicon enrichment columns."""

    sentiment: float | None = None
    event_type: str | None = None
    event_label: str | None = None


def _doc_id(provider: str, url: str) -> str:
    """Stable, filesystem-safe id from provider + URL."""
    h = hashlib.sha256(f"{provider}:{url}".encode()).hexdigest()[:24]
    return f"{provider[:12]}:{h}"


def _body_path(data_dir: Path, doc_id: str) -> Path:
    safe = doc_id.replace(":", "_")
    shard = safe[:2]
    return data_dir / "docs" / "news" / shard / f"{safe}.gz"


def _write_body(data_dir: Path, doc_id: str, text: str) -> Path:
    path = _body_path(data_dir, doc_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(text.encode(), compresslevel=6))
    return path


def _recent_simhashes(duck: DuckDB, since: datetime) -> list[int]:
    """Fingerprints of items ingested in the dedup window (None filtered out)."""
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT simhash FROM document WHERE ingested_at > ? AND simhash IS NOT NULL",
            [since],
        ).fetchall()
    return [int(r[0]) for r in rows if r[0] is not None]


def _is_duplicate(fingerprint: int, existing: list[int]) -> bool:
    return any(hamming(fingerprint, h) <= DUPLICATE_THRESHOLD for h in existing)


def _fingerprint(item: NewsItem) -> int:
    return simhash(f"{item.title} {item.summary or ''}")


def save_news_items(
    duck: DuckDB,
    items: list[NewsItem],
    provider: str,
    *,
    data_dir: Path | None = None,
) -> int:
    """Ingest a batch of NewsItems; returns the count actually inserted (dedup applied)."""
    if not items:
        return 0

    now = datetime.now(UTC)
    dedup_since = now - timedelta(hours=_DEDUP_WINDOW_HOURS)

    existing_hashes = _recent_simhashes(duck, dedup_since)
    inserted = 0

    for item in items:
        doc_id = _doc_id(provider, item.url)
        fp = _fingerprint(item)

        if _is_duplicate(fp, existing_hashes):
            # Document already exists; upsert its symbol associations in case
            # they were missing from pre-migration-0018 inserts.
            _save_symbols(duck, _doc_id(provider, item.url), item.symbols)
            continue

        body_path: str | None = None
        if item.summary and len(item.summary) > 200 and data_dir:
            try:
                p = _write_body(data_dir, doc_id, item.summary)
                body_path = str(p)
            except OSError:
                pass

        try:
            with duck.cursor() as cur:
                cur.execute(
                    "INSERT OR IGNORE INTO document "
                    "(id, type, provider, url, title, body_path, summary, "
                    "published_at, ingested_at, simhash) "
                    "VALUES (?, 'news', ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        doc_id,
                        provider,
                        item.url,
                        item.title,
                        body_path,
                        item.summary[:2000] if item.summary else None,
                        item.published_at,
                        now,
                        fp,
                    ],
                )
                affected = cur.rowcount
            # Always upsert symbols — existing docs may have missed them if the
            # doc_symbol constraint was absent before migration 0018.
            _save_symbols(duck, doc_id, item.symbols)
            if affected > 0:
                existing_hashes.append(fp)
                inserted += 1
        except Exception:
            log.exception("Failed to store document %s", doc_id)

    return inserted


def save_social_posts(
    duck: DuckDB,
    posts: list[SocialPost],
    provider: str,
    symbol: str,
    *,
    data_dir: Path | None = None,
) -> int:
    """Ingest social posts (reddit, stocktwits) for a symbol."""
    if not posts:
        return 0
    now = datetime.now(UTC)
    inserted = 0
    for post in posts:
        doc_id = _doc_id(provider, post.url or post.id)
        fp = simhash(post.text)
        try:
            with duck.cursor() as cur:
                cur.execute(
                    "INSERT OR IGNORE INTO document "
                    "(id, type, provider, url, title, body_path, summary, "
                    "published_at, ingested_at, simhash) "
                    "VALUES (?, 'social', ?, ?, ?, NULL, ?, ?, ?, ?)",
                    [
                        doc_id,
                        provider,
                        post.url or "",
                        post.text[:200],
                        post.text[:2000],
                        post.created_at,
                        now,
                        fp,
                    ],
                )
                affected = cur.rowcount
            _save_symbols(duck, doc_id, [symbol])
            if affected > 0:
                inserted += 1
        except Exception:
            log.exception("Failed to store social post %s", doc_id)
    return inserted


def _to_dt(v: object) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def _save_symbols(duck: DuckDB, doc_id: str, symbols: list[str]) -> None:
    if not symbols:
        return
    rows = [(doc_id, s.upper()) for s in symbols if s]
    with duck.cursor() as cur:
        cur.executemany(
            "INSERT INTO doc_symbol (doc_id, symbol) VALUES (?, ?)"
            " ON CONFLICT (doc_id, symbol) DO NOTHING",
            rows,
        )


def _enrich_row(r: object) -> tuple[float | None, str | None, str | None]:
    """Unpack (sentiment, event_type, event_label) from columns 8..10."""
    row: tuple[object, ...] = r  # type: ignore[assignment]
    s = row[8]
    et = row[9]
    el = row[10]
    sent = float(s) if isinstance(s, (int, float)) else None
    return (sent, str(et) if et else None, str(el) if el else None)


def recent_for_symbol(
    duck: DuckDB,
    symbol: str,
    *,
    limit: int = 50,
    since: datetime | None = None,
) -> list[StoredDocEnriched]:
    """News and social items tagged to a symbol, newest first (with enrichment)."""
    sym = symbol.upper()
    params: list[object] = [sym]
    if since:
        params.append(since)
    params.append(limit)

    sql = (
        "SELECT d.id, d.type, d.provider, d.url, d.title, d.summary, "
        "d.published_at, d.ingested_at, e.sentiment, e.event_type, e.event_label "
        "FROM document d "
        "JOIN doc_symbol ds ON ds.doc_id = d.id "
        "LEFT JOIN doc_enrich e ON e.doc_id = d.id "
        "WHERE ds.symbol = ?"
        + (" AND d.published_at > ?" if since else "")
        + " ORDER BY d.published_at DESC LIMIT ?"
    )
    with duck.cursor() as cur:
        rows = cur.execute(sql, params).fetchall()

    result: list[StoredDocEnriched] = []
    for r in rows:
        sentiment, event_type, event_label = _enrich_row(r)
        result.append(
            StoredDocEnriched(
                id=str(r[0]),
                type=str(r[1]),  # type: ignore[arg-type]
                provider=str(r[2]),
                url=str(r[3]),
                title=str(r[4]),
                summary=str(r[5]) if r[5] else None,
                published_at=_to_dt(r[6]),
                ingested_at=_to_dt(r[7]),
                symbols=[sym],
                sentiment=sentiment,
                event_type=event_type,
                event_label=event_label,
            )
        )
    return result


def recent_for_symbols(
    duck: DuckDB,
    symbols: list[str],
    *,
    limit: int = 100,
    since: datetime | None = None,
) -> list[StoredDocEnriched]:
    """News for a set of symbols (watchlist feed); deduped by doc id (with enrichment)."""
    if not symbols:
        return []
    sym_list = [s.upper() for s in symbols]
    placeholders = ", ".join("?" * len(sym_list))
    params: list[object] = list(sym_list)
    if since:
        params.append(since)
    params.append(limit)

    sql = (
        "SELECT DISTINCT d.id, d.type, d.provider, d.url, d.title, d.summary, "
        "d.published_at, d.ingested_at, e.sentiment, e.event_type, e.event_label "
        "FROM document d "
        "JOIN doc_symbol ds ON ds.doc_id = d.id "
        "LEFT JOIN doc_enrich e ON e.doc_id = d.id "
        "WHERE ds.symbol IN ("
        + placeholders
        + ")"
        + (" AND d.published_at > ?" if since else "")
        + " ORDER BY d.published_at DESC LIMIT ?"
    )
    with duck.cursor() as cur:
        rows = cur.execute(sql, params).fetchall()

    result: list[StoredDocEnriched] = []
    for r in rows:
        sentiment, event_type, event_label = _enrich_row(r)
        result.append(
            StoredDocEnriched(
                id=str(r[0]),
                type=str(r[1]),  # type: ignore[arg-type]
                provider=str(r[2]),
                url=str(r[3]),
                title=str(r[4]),
                summary=str(r[5]) if r[5] else None,
                published_at=_to_dt(r[6]),
                ingested_at=_to_dt(r[7]),
                symbols=sym_list,
                sentiment=sentiment,
                event_type=event_type,
                event_label=event_label,
            )
        )
    return result
