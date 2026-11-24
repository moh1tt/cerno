# SPDX-License-Identifier: AGPL-3.0-or-later
"""Form 13F data in DuckDB (EQ-70): loading data sets, mapping CUSIPs, reading positions.

Point in time (rule 5): a report counts from its `filed_at`. For each manager and quarter
the effective report is the latest original or restatement known by the cutoff, plus every
"new holdings" amendment filed after it. A quarter is shown only once its filing deadline
(45 days after quarter end) has passed and a loaded data set covers that deadline, so a
quarter is never shown with half its reports missing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import duckdb

from cerno.jobs.universe import stage_rows
from cerno.plugin_sdk.schemas import CusipMatch, Form13FBatch, Form13FDataset
from cerno.quant.institutions import Position
from cerno.storage.duck import DuckDB

DEADLINE = timedelta(days=45)
"""13F reports are due within 45 days of quarter end."""
REMAP_AFTER = timedelta(days=90)
"""Unmapped CUSIPs are looked up again after this long (new listings, OpenFIGI updates)."""
MAP_TYPES = ("common", "adr", "partnership", "unit", None)
"""Mapped security types kept: equities only (no ETFs or funds as \"companies\")."""


@dataclass(frozen=True, slots=True)
class Loaded:
    id: str
    label: str
    filed_from: date
    filed_to: date
    filings: int
    holdings: int
    loaded_at: datetime


def loaded(duck: DuckDB) -> list[Loaded]:
    """Data sets in the database, newest first."""
    with duck.cursor() as cur:
        rows = cur.execute(
            # epoch(): TIMESTAMPTZ results would need pytz.
            "SELECT id, label, filed_from, filed_to, filings, holdings, epoch(loaded_at) "
            "FROM f13_dataset ORDER BY filed_to DESC"
        ).fetchall()
    return [
        Loaded(r[0], r[1], r[2], r[3], int(r[4]), int(r[5]), datetime.fromtimestamp(r[6], UTC))
        for r in rows
    ]


def _drop(cur: duckdb.DuckDBPyConnection, dataset_ids: Sequence[str]) -> None:
    if not dataset_ids:
        return
    marks = ", ".join("?" for _ in dataset_ids)
    ids = list(dataset_ids)
    execute = cur.execute
    execute(
        f"DELETE FROM f13_holding WHERE accession IN "  # noqa: S608 (placeholders only)
        f"(SELECT accession FROM f13_filing WHERE dataset_id IN ({marks}))",
        ids,
    )
    execute(f"DELETE FROM f13_filing WHERE dataset_id IN ({marks})", ids)  # noqa: S608
    execute(f"DELETE FROM f13_dataset WHERE id IN ({marks})", ids)  # noqa: S608


def begin(duck: DuckDB, dataset_id: str) -> None:
    """Remove a data set's rows before (re)loading it."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            _drop(cur, [dataset_id])
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


def write_batch(duck: DuckDB, dataset_id: str, batch: Form13FBatch) -> int:
    """Store one streamed batch; returns the holdings written."""
    filings = [
        (f.accession, dataset_id, f.filer_cik, f.filer_name, f.form, f.period, f.filed_at,
         f.amendment_type)
        for f in batch.filings
    ]  # fmt: skip
    holdings = [(h.accession, h.cusip, h.shares, h.value_usd) for h in batch.holdings]
    names: dict[str, tuple[str, str | None]] = {}
    for h in batch.holdings:
        name, figi = names.get(h.cusip, (h.issuer_name, h.figi))
        names[h.cusip] = (name or h.issuer_name, figi or h.figi)
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            if filings:
                stage_rows(
                    cur,
                    "stage_f13_filing",
                    "accession VARCHAR, dataset_id VARCHAR, filer_cik VARCHAR, "
                    "filer_name VARCHAR, form VARCHAR, period DATE, filed_at TIMESTAMPTZ, "
                    "amendment_type VARCHAR",
                    filings,
                )
                cur.execute(
                    "INSERT INTO f13_filing SELECT * FROM stage_f13_filing "
                    "ON CONFLICT (accession) DO NOTHING"
                )
            if holdings:
                stage_rows(
                    cur,
                    "stage_f13_holding",
                    "accession VARCHAR, cusip VARCHAR, shares DOUBLE, value_usd DOUBLE",
                    holdings,
                )
                cur.execute("INSERT INTO f13_holding SELECT * FROM stage_f13_holding")
                stage_rows(
                    cur,
                    "stage_f13_cusip",
                    "cusip VARCHAR, issuer_name VARCHAR, reported_figi VARCHAR",
                    [(c, n, f) for c, (n, f) in names.items()],
                )
                cur.execute(
                    "INSERT INTO f13_cusip (cusip, issuer_name, reported_figi) "
                    "SELECT * FROM stage_f13_cusip ON CONFLICT (cusip) DO UPDATE SET "
                    "issuer_name = excluded.issuer_name, "
                    "reported_figi = coalesce(excluded.reported_figi, f13_cusip.reported_figi)"
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return len(holdings)


_LINK = """
UPDATE f13_cusip SET security_id = s.id
FROM security s
WHERE f13_cusip.security_id IS NULL AND (
    (f13_cusip.figi IS NOT NULL AND s.figi = f13_cusip.figi)
    OR (f13_cusip.reported_figi IS NOT NULL
        AND (s.figi = f13_cusip.reported_figi OR s.share_class_figi = f13_cusip.reported_figi))
    -- By ticker when the FIGIs can't disagree (either side not looked up yet).
    OR (f13_cusip.symbol IS NOT NULL AND s.ticker = f13_cusip.symbol AND s.active
        AND (f13_cusip.figi IS NULL OR s.figi IS NULL))
)
"""


def _counts(cur: duckdb.DuckDBPyConnection) -> None:
    cur.execute(
        "UPDATE f13_cusip SET holders = coalesce(a.holders, 0), value_usd = coalesce(a.v, 0) "
        "FROM (SELECT c.cusip, count(DISTINCT h.accession) AS holders, sum(h.value_usd) AS v "
        "      FROM f13_cusip c LEFT JOIN f13_holding h USING (cusip) GROUP BY c.cusip) a "
        "WHERE f13_cusip.cusip = a.cusip"
    )


def finish(
    duck: DuckDB,
    dataset: Form13FDataset,
    provider: str,
    now: datetime,
    *,
    keep: Sequence[str],
) -> None:
    """Record a loaded data set, drop data sets not in `keep`, refresh per-CUSIP counts
    and link CUSIPs whose FIGI or mapped ticker is already known."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            filings, holdings = cur.execute(
                "SELECT count(DISTINCT f.accession), count(h.accession) FROM f13_filing f "
                "LEFT JOIN f13_holding h USING (accession) WHERE f.dataset_id = ?",
                [dataset.id],
            ).fetchone() or (0, 0)
            cur.execute(
                "INSERT OR REPLACE INTO f13_dataset VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [dataset.id, dataset.label, dataset.filed_from, dataset.filed_to, filings,
                 holdings, provider, now],
            )  # fmt: skip
            stale = [
                r[0]
                for r in cur.execute("SELECT id FROM f13_dataset").fetchall()
                if r[0] not in set(keep) | {dataset.id}
            ]
            _drop(cur, stale)
            _fix_thousands(cur)
            _counts(cur)
            cur.execute(_LINK)
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


THOUSANDS_BAND = (3000, 300)
"""A position's price (value / shares) between 1/3000 and 1/300 of the median price other
managers report for the CUSIP that quarter was reported in thousands of dollars."""
MIN_PEERS = 5

_FIX_THOUSANDS = f"""
UPDATE f13_holding SET value_usd = f13_holding.value_usd * 1000
FROM (
    SELECT DISTINCT h.accession, h.cusip, m.price
    FROM f13_holding h JOIN f13_filing f USING (accession)
    JOIN (
        SELECT h.cusip, f.period, median(h.value_usd / h.shares) AS price
        FROM f13_holding h JOIN f13_filing f USING (accession)
        GROUP BY h.cusip, f.period HAVING count(*) >= {MIN_PEERS}
    ) m ON m.cusip = h.cusip AND m.period = f.period
    WHERE m.price > 0
      AND h.value_usd / h.shares
          BETWEEN m.price / {THOUSANDS_BAND[0]} AND m.price / {THOUSANDS_BAND[1]}
) x
WHERE f13_holding.accession = x.accession AND f13_holding.cusip = x.cusip
  AND f13_holding.value_usd / f13_holding.shares
      BETWEEN x.price / {THOUSANDS_BAND[0]} AND x.price / {THOUSANDS_BAND[1]}
"""  # noqa: S608 (constants only)


def _fix_thousands(cur: duckdb.DuckDBPyConnection) -> None:
    """Some managers still report VALUE in thousands after SEC's 2023 switch to dollars:
    scale positions whose price is ~1000x below their peers'. Idempotent."""
    cur.execute(_FIX_THOUSANDS)


def pending(duck: DuckDB, now: datetime, limit: int) -> tuple[list[str], int]:
    """Unmapped CUSIPs to look up, most valuable first, and how many are due in total."""
    where = (
        "security_id IS NULL AND holders > 0 AND figi IS NULL "
        "AND (mapped_at IS NULL OR mapped_at < ?)"
    )
    since = now - REMAP_AFTER
    with duck.cursor() as cur:
        rows = cur.execute(
            f"SELECT cusip FROM f13_cusip WHERE {where} "  # noqa: S608 (constant)
            "ORDER BY value_usd DESC, cusip LIMIT ?",
            [since, limit],
        ).fetchall()
        total = cur.execute(
            f"SELECT count(*) FROM f13_cusip WHERE {where}",  # noqa: S608 (constant)
            [since],
        ).fetchone()
    return [r[0] for r in rows], int(total[0]) if total else 0


def record_matches(
    duck: DuckDB,
    asked: Sequence[str],
    matches: Sequence[CusipMatch],
    provider: str,
    now: datetime,
) -> int:
    """Store lookups (unknown CUSIPs too, so they wait `REMAP_AFTER`); returns how many
    CUSIPs now point at a security in the universe."""
    found = {m.cusip: m for m in matches if m.security_type in MAP_TYPES}
    rows = [
        (c, found[c].symbol if c in found else None, found[c].figi if c in found else None,
         found[c].security_type if c in found else None)
        for c in asked
    ]  # fmt: skip
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            stage_rows(
                cur,
                "stage_f13_map",
                "cusip VARCHAR, symbol VARCHAR, figi VARCHAR, security_type VARCHAR",
                rows,
            )
            cur.execute(
                "UPDATE f13_cusip SET symbol = m.symbol, figi = m.figi, "
                "security_type = m.security_type, mapped_at = ?, map_provider = ? "
                "FROM stage_f13_map m WHERE f13_cusip.cusip = m.cusip",
                [now, provider],
            )
            cur.execute(_LINK)
            linked = cur.execute(
                "SELECT count(*) FROM f13_cusip c JOIN stage_f13_map m USING (cusip) "
                "WHERE c.security_id IS NOT NULL"
            ).fetchone()
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return int(linked[0]) if linked else 0


def link(duck: DuckDB) -> None:
    """Re-link CUSIPs to securities: securities join the universe after their CUSIPs were
    looked up (universe syncs, symbols resolved on first visit)."""
    with duck.cursor() as cur:
        cur.execute(_LINK)


# --- reading ------------------------------------------------------------------------------


def periods(duck: DuckDB, cutoff: datetime) -> list[date]:
    """Complete quarters known at `cutoff`, newest first (see module docstring)."""
    today = cutoff.date()
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT DISTINCT f.period FROM f13_filing f "
            "WHERE f.filed_at <= ? AND f.period + INTERVAL 45 DAY <= ? "
            "AND EXISTS (SELECT 1 FROM f13_dataset d WHERE "
            "    d.filed_from <= f.period + INTERVAL 45 DAY "
            "    AND f.period + INTERVAL 45 DAY <= d.filed_to) "
            "ORDER BY f.period DESC",
            [cutoff, today],
        ).fetchall()
    return [r[0] for r in rows]


_EFFECTIVE = """
WITH f AS (
    SELECT * FROM f13_filing WHERE period = ? AND filed_at <= ?
), base AS (
    -- Same-day reports: the later accession number wins, so the choice is deterministic.
    SELECT filer_cik, arg_max(accession, {'t': filed_at, 'a': accession}) AS accession,
           max(filed_at) AS at
    FROM f WHERE amendment_type IS DISTINCT FROM 'new_holdings'
    GROUP BY filer_cik
), effective AS (
    SELECT filer_cik, accession FROM base
    UNION
    SELECT f.filer_cik, f.accession FROM f JOIN base b USING (filer_cik)
    WHERE f.amendment_type = 'new_holdings' AND f.filed_at >= b.at
)
"""


def positions(
    duck: DuckDB, security_ids: Sequence[str], period: date, cutoff: datetime
) -> dict[str, Position]:
    """Each manager's shares and value across `security_ids` for one quarter, by CIK."""
    if not security_ids:
        return {}
    marks = ", ".join("?" for _ in security_ids)
    sql = (
        f"{_EFFECTIVE} SELECT e.filer_cik, sum(h.shares), sum(h.value_usd) "  # noqa: S608 (placeholders only)
        "FROM effective e JOIN f13_holding h USING (accession) "
        f"WHERE h.cusip IN (SELECT cusip FROM f13_cusip WHERE security_id IN ({marks})) "
        "GROUP BY e.filer_cik"
    )
    with duck.cursor() as cur:
        rows = cur.execute(sql, [period, cutoff, *security_ids]).fetchall()
        ciks = [r[0] for r in rows]
        names = dict(
            cur.execute(
                "SELECT filer_cik, arg_max(filer_name, filed_at) FROM f13_filing "
                "WHERE filer_cik IN (SELECT unnest(?::VARCHAR[])) AND filed_at <= ? "
                "GROUP BY filer_cik",
                [ciks, cutoff],
            ).fetchall()
        )
    return {
        cik: Position(cik, names.get(cik, f"CIK {cik}"), float(shares), float(value))
        for cik, shares, value in rows
        if shares and shares > 0
    }


def reporters(duck: DuckDB, period: date, cutoff: datetime) -> set[str]:
    """Managers whose effective report for the quarter has any share positions (an empty
    report doesn't tell whether a position is new or sold)."""
    sql = (
        f"{_EFFECTIVE} SELECT DISTINCT e.filer_cik "  # noqa: S608 (constants only)
        "FROM effective e JOIN f13_holding h USING (accession)"
    )
    with duck.cursor() as cur:
        return {r[0] for r in cur.execute(sql, [period, cutoff]).fetchall()}


def securities(duck: DuckDB, issuer_id: str) -> list[str]:
    """The issuer's securities that any 13F CUSIP maps to."""
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT DISTINCT c.security_id FROM f13_cusip c JOIN security s "
            "ON s.id = c.security_id WHERE s.issuer_id = ? ORDER BY 1",
            [issuer_id],
        ).fetchall()
    return [r[0] for r in rows]


def mapping_stats(duck: DuckDB) -> tuple[int, int]:
    """(CUSIPs linked to a security, CUSIPs still waiting for a lookup)."""
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT count(*) FILTER (WHERE security_id IS NOT NULL), "
            "count(*) FILTER (WHERE security_id IS NULL AND mapped_at IS NULL AND holders > 0) "
            "FROM f13_cusip"
        ).fetchone()
    return (int(row[0]), int(row[1])) if row else (0, 0)
