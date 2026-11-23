# SPDX-License-Identifier: AGPL-3.0-or-later
"""`watch_filings`: the EDGAR filing watcher (P1-03d, MD-42).

Every 10 minutes the latest-filings feed (`filings.latest`) is read from where the last run
stopped. Each known company's newest periodic report is stamped on its issuer row
(`report_at`); tracked companies with a report newer than their stored statements are then
refreshed at once, the rest when they're next opened (`cerno.jobs.fundamentals.report_due`).

SEC's feed covers only the last few business days: reports filed while Cerno was off longer
than that are picked up by the 30-day refresh instead.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from cerno.jobs.universe import issuer_id_for_cik, stage_rows
from cerno.plugin_sdk.schemas import LatestFiling
from cerno.storage.duck import DuckDB

PROVIDERS = ("sec_edgar",)
FEED = "periodic_reports"
FORMS = (
    "10-K", "10-K/A", "10-KT", "10-KT/A", "10-Q", "10-Q/A",
    "20-F", "20-F/A", "40-F", "40-F/A",
)  # fmt: skip
"""Filings that carry financial statements (amendments may restate them)."""
OVERLAP = timedelta(minutes=30)
"""Re-read this much before the cursor: entries can appear a little after their acceptance
time, so the newest entry seen isn't a strict boundary."""
FEED_LIMIT = 5000
REFRESH_PER_RUN = 20
"""Company-facts documents are 1-10 MB; peak earnings days bring ~100 S&P 10-Qs."""


def cursor(duck: DuckDB) -> datetime | None:
    with duck.cursor() as cur:
        row = cur.execute(
            # epoch(): TIMESTAMPTZ results would need pytz.
            "SELECT epoch(seen_at) FROM feed_cursor WHERE feed = ?",
            [FEED],
        ).fetchone()
    return datetime.fromtimestamp(float(row[0]), UTC) if row else None


def since(duck: DuckDB) -> datetime | None:
    """Where the next read starts (None: the whole feed)."""
    last = cursor(duck)
    return last - OVERLAP if last else None


def record(duck: DuckDB, filings: Sequence[LatestFiling]) -> list[str]:
    """Stamp each known company's newest report and move the cursor; returns the issuer ids
    whose newest report changed."""
    rows = [
        (issuer_id_for_cik(f.cik), f.filed_at, f.form, f.accession)
        for f in filings
        if f.cik.isdigit()
    ]
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            changed: list[str] = []
            if rows:
                stage_rows(
                    cur,
                    "stage_report",
                    "issuer_id VARCHAR, filed_at TIMESTAMPTZ, form VARCHAR, accession VARCHAR",
                    rows,
                )
                newest = (
                    "SELECT issuer_id, max(filed_at) AS filed_at, "
                    "arg_max(form, filed_at) AS form, arg_max(accession, filed_at) AS accession "
                    "FROM stage_report GROUP BY issuer_id"
                )
                found = cur.execute(
                    f"SELECT n.issuer_id FROM ({newest}) n JOIN issuer i ON i.id = n.issuer_id "  # noqa: S608
                    "WHERE i.report_at IS NULL OR n.filed_at > i.report_at "
                    "OR (n.filed_at = i.report_at AND n.accession <> i.report_accession) "
                    "ORDER BY n.issuer_id"
                ).fetchall()
                changed = [str(r[0]) for r in found]
                cur.execute(
                    f"UPDATE issuer SET report_at = n.filed_at, report_form = n.form, "  # noqa: S608
                    f"report_accession = n.accession FROM ({newest}) n "
                    "WHERE issuer.id = n.issuer_id AND list_contains(?, issuer.id)",
                    [changed],
                )
                cur.execute(
                    "INSERT INTO feed_cursor VALUES (?, ?) ON CONFLICT (feed) DO UPDATE "
                    "SET seen_at = greatest(feed_cursor.seen_at, excluded.seen_at)",
                    [FEED, max(f.filed_at for f in filings)],
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return changed
