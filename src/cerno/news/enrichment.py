# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lexicon-tier enrichment pipeline (P2-02, NS-2/3).

Processes unenriched documents (LEFT JOIN on doc_enrich) in batches:
  - Sentiment score via lexicon tier
  - Event type classification via keyword patterns on title+summary
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from cerno.storage.duck import DuckDB

from .lexicon import score as lex_score

log = logging.getLogger(__name__)

# --- Event type patterns (NS-3) ------------------------------------
# Each entry: (event_type_id, human_label, regex_pattern_on_title)
# Patterns are matched case-insensitively; first match wins.

_EVENT_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "earnings_beat",
        "Earnings beat",
        re.compile(
            r"\b(beat|beats|topped|exceeded|surpassed)\b.*\b(earn|eps|estimate|expectation)", re.I
        ),
    ),
    (
        "earnings_miss",
        "Earnings miss",
        re.compile(
            r"\b(miss|misses|missed|below|disappoint)\b.*\b(earn|eps|estimate|expectation)", re.I
        ),
    ),
    (
        "earnings_results",
        "Earnings results",
        re.compile(
            r"\b(earn|quarterly\s+result|q[1-4]\s+result|annual\s+result|full.year\s+result)\b",
            re.I,
        ),
    ),
    (
        "guidance_raised",
        "Guidance raised",
        re.compile(r"\b(rais|increas|upgrad)\w*\b.{0,30}\b(guid|outlook|forecast|target)\b", re.I),
    ),
    (
        "guidance_cut",
        "Guidance cut",
        re.compile(
            r"\b(cut|lower|reduc|slash)\w*\b.{0,30}\b(guid|outlook|forecast|target)\b", re.I
        ),
    ),
    (
        "analyst_upgrade",
        "Analyst upgrade",
        re.compile(r"\b(upgrad\w*|outperform|overweight|buy\s+rating|initiat\w*.*buy)\b", re.I),
    ),
    (
        "analyst_downgrade",
        "Analyst downgrade",
        re.compile(
            r"\b(downgrad\w*|underperform|underweight|sell\s+rating|reduc\w*.*hold)\b", re.I
        ),
    ),
    (
        "price_target_raised",
        "Price target raised",
        re.compile(r"\b(rais|increas|hike)\w*\b.{0,20}\bprice\s+target\b", re.I),
    ),
    (
        "price_target_cut",
        "Price target cut",
        re.compile(r"\b(cut|lower|reduc|slash)\w*\b.{0,20}\bprice\s+target\b", re.I),
    ),
    (
        "m_a",
        "M&A",
        re.compile(r"\b(acquir|merger|acquis|takeover|buyout|bought\s+by)\b", re.I),
    ),
    (
        "offering",
        "Stock offering",
        re.compile(
            r"\b(public\s+offer|secondary\s+offer|share\s+offer|prices\s+shares|stock\s+offer|ipo)\b",
            re.I,
        ),
    ),
    (
        "buyback",
        "Share buyback",
        re.compile(r"\b(buyback|share\s+repurchase|stock\s+repurchase)\b", re.I),
    ),
    (
        "dividend_change",
        "Dividend change",
        re.compile(
            r"\b(dividend|div\b).{0,20}\b(rais|increas|cut|slash|initiat|declar|suspend)\b", re.I
        ),
    ),
    (
        "executive_change",
        "Executive change",
        re.compile(
            r"\b(appoint|names|hire|resig|depart|replac|step\s+down)\b.{0,30}\b(ceo|cfo|cto|president|chair|officer|direct)\b",
            re.I,
        ),
    ),
    (
        "product_launch",
        "Product launch",
        re.compile(
            r"\b(launch|introduc|unveil|announc|releas).{0,20}\b(product|service|platform|chip|model|device)\b",
            re.I,
        ),
    ),
    (
        "regulatory",
        "Regulatory action",
        re.compile(
            r"\b(regulat|sec\b|ftc\b|doj\b|antitrust|fine|penalty|settlement|investig)\b", re.I
        ),
    ),
    (
        "legal",
        "Legal action",
        re.compile(r"\b(lawsuit|sue|sued|litigation|class.action|plaintiff)\b", re.I),
    ),
    (
        "cyber_incident",
        "Cyber incident",
        re.compile(
            r"\b(cyber|ransomware|data.breach|hack|data.leak|cybersecurity.incident)\b", re.I
        ),
    ),
    (
        "contract_win",
        "Contract win",
        re.compile(
            r"\b(win|wins|won|award|awarded).{0,20}\b(contract|deal|order|agreement)\b", re.I
        ),
    ),
    (
        "layoffs",
        "Layoffs",
        re.compile(r"\b(layoff|lay.off|cut\s+job|reduc\w*\s+workforce|redund|restructur)\b", re.I),
    ),
]


def detect_event(text: str) -> tuple[str, str] | None:
    """Return (event_type_id, label) for the first matching pattern, or None."""
    for event_type, label, pattern in _EVENT_PATTERNS:
        if pattern.search(text):
            return event_type, label
    return None


def enrich_pending(duck: DuckDB, *, batch_size: int = 200) -> int:
    """Enrich up to `batch_size` unenriched docs. Returns count enriched."""
    now = datetime.now(UTC)

    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT d.doc_id, d.title, d.summary "
            "FROM (SELECT id AS doc_id, title, summary FROM document) d "
            "LEFT JOIN doc_enrich e ON e.doc_id = d.doc_id "
            "WHERE e.doc_id IS NULL "
            "LIMIT ?",
            [batch_size],
        ).fetchall()

    if not rows:
        return 0

    to_insert: list[tuple[str, float | None, str | None, str | None, datetime]] = []
    for row in rows:
        doc_id = str(row[0])
        title = str(row[1] or "")
        summary = str(row[2] or "")
        text = f"{title} {summary}".strip()

        raw_score = lex_score(text)
        sentiment: float | None = raw_score if raw_score != 0.0 else None
        event = detect_event(title or text)
        event_type: str | None = event[0] if event else None
        event_label: str | None = event[1] if event else None

        to_insert.append((doc_id, sentiment, event_type, event_label, now))

    with duck.cursor() as cur:
        cur.executemany(
            "INSERT OR IGNORE INTO doc_enrich "
            "(doc_id, sentiment, event_type, event_label, tier, enriched_at) "
            "VALUES (?, ?, ?, ?, 'lexicon', ?)",
            to_insert,
        )

    log.debug("Enriched %d documents (lexicon tier)", len(to_insert))
    return len(to_insert)
