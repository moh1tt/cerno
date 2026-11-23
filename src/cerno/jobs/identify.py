# SPDX-License-Identifier: AGPL-3.0-or-later
"""`identify_securities`: FIGI and security type for each listing (MD-10, MD-14).

Active listings never looked up, or looked up more than `STALE_AFTER` ago, are sent to a
`reference.identifiers` provider (OpenFIGI) in batches of `BATCH`, at most `MAX_PER_RUN` per
run: watched symbols, S&P 500 members and core ETFs first. The answer sets the composite
FIGI and the type, which is how ADRs and other depositary receipts get flagged; once a
listing is identified, universe providers can no longer overwrite its type.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from cerno.jobs.universe import stage_rows
from cerno.reference.lists import SP500
from cerno.storage.duck import DuckDB

STALE_AFTER = timedelta(days=180)
"""FIGIs never change; types rarely do. Re-check twice a year to catch conversions."""
MAX_PER_RUN = 2500
"""250 OpenFIGI calls: about 10 minutes at the keyless 25 calls/minute."""
BATCH = 10
"""Symbols per provider call: OpenFIGI's keyless batch size."""
PROVIDERS = ("openfigi",)


@dataclass(frozen=True, slots=True)
class Listing:
    security_id: str
    ticker: str


@dataclass(frozen=True, slots=True)
class Identified:
    security_id: str
    figi: str | None
    share_class_figi: str | None
    security_type: str | None


def pending(
    duck: DuckDB, now: datetime, *, watched: Sequence[str] = (), limit: int = MAX_PER_RUN
) -> tuple[list[Listing], int]:
    """Listings due a lookup, most wanted first, and how many are due in total."""
    due = (
        "FROM security s LEFT JOIN index_member m ON m.security_id = s.id "
        "AND m.index_id = ? AND m.valid_to IS NULL "
        "WHERE s.active AND (s.identified_at IS NULL OR s.identified_at < ?) "
    )
    stale = now - STALE_AFTER
    with duck.cursor() as cur:
        total = cur.execute(f"SELECT count(DISTINCT s.id) {due}", [SP500, stale]).fetchone()
        rows = cur.execute(
            "SELECT s.id, s.ticker, max(CASE WHEN list_contains(?, s.ticker) THEN 2 "
            "WHEN m.security_id IS NOT NULL OR s.type = 'etf' THEN 1 ELSE 0 END) AS priority "
            f"{due}"
            # Never-checked first, then the stalest (not selected: TIMESTAMPTZ needs pytz).
            "GROUP BY s.id, s.ticker "
            "ORDER BY priority DESC, any_value(s.identified_at) NULLS FIRST, s.ticker LIMIT ?",
            [list(watched), SP500, stale, limit],
        ).fetchall()
    return [Listing(str(r[0]), str(r[1])) for r in rows], int(total[0]) if total else 0


def write_identifiers(
    duck: DuckDB,
    found: Sequence[Identified],
    missing: Sequence[str],
    provider: str,
    now: datetime,
) -> None:
    """Store what was found; mark misses as checked so they wait until stale.

    An unknown type keeps the stored one (OpenFIGI has types Cerno doesn't map).
    """
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            if found:
                stage_rows(
                    cur,
                    "stage_ident",
                    "id VARCHAR, figi VARCHAR, share_class_figi VARCHAR, type VARCHAR",
                    [(f.security_id, f.figi, f.share_class_figi, f.security_type) for f in found],
                )
                cur.execute(
                    "UPDATE security SET figi = coalesce(t.figi, security.figi), "
                    "share_class_figi = coalesce(t.share_class_figi, security.share_class_figi), "
                    "type = coalesce(t.type, security.type), "
                    "identified_at = ?, identifier_provider = ? "
                    "FROM stage_ident t WHERE security.id = t.id",
                    [now, provider],
                )
            if missing:
                cur.execute(
                    "UPDATE security SET identified_at = ? WHERE list_contains(?, id)",
                    [now, list(missing)],
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
