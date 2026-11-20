# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parquet tables of the demo dataset: schemas, writer (build time) and reader (runtime).

DuckDB (already a core dependency) does the Parquet IO, so the runtime needs no
pyarrow/polars. Timestamps are stored as naive UTC and made aware on read.
"""

from __future__ import annotations

import csv
import tempfile
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from importlib import resources
from pathlib import Path
from typing import Any

import duckdb

Row = dict[str, Any]

# table → ordered (column, DuckDB type)
SCHEMAS: dict[str, tuple[tuple[str, str], ...]] = {
    "securities": (
        ("symbol", "VARCHAR"), ("name", "VARCHAR"), ("cik", "VARCHAR"), ("exchange", "VARCHAR"),
        ("sector", "VARCHAR"), ("industry", "VARCHAR"), ("sic", "VARCHAR"),
        ("country", "VARCHAR"), ("website", "VARCHAR"),
    ),
    "facts": (
        ("symbol", "VARCHAR"), ("concept", "VARCHAR"), ("value", "DOUBLE"), ("unit", "VARCHAR"),
        ("period_type", "VARCHAR"), ("period_start", "DATE"), ("period_end", "DATE"),
        ("fiscal_year", "INTEGER"), ("fiscal_period", "VARCHAR"), ("filed_at", "TIMESTAMP"),
        ("form", "VARCHAR"), ("accession", "VARCHAR"),
    ),
    "shares": (
        ("symbol", "VARCHAR"), ("as_of", "DATE"), ("shares", "DOUBLE"), ("filed_at", "TIMESTAMP"),
    ),
    "filings": (
        ("symbol", "VARCHAR"), ("accession", "VARCHAR"), ("form", "VARCHAR"),
        ("filed_at", "TIMESTAMP"), ("period_of_report", "DATE"), ("url", "VARCHAR"),
        ("description", "VARCHAR"),
    ),
    "bars_1d": (
        ("symbol", "VARCHAR"), ("session", "INTEGER"), ("open", "DOUBLE"), ("high", "DOUBLE"),
        ("low", "DOUBLE"), ("close", "DOUBLE"), ("volume", "DOUBLE"),
    ),
    "bars_1m": (
        ("symbol", "VARCHAR"), ("minute", "INTEGER"), ("open", "DOUBLE"), ("high", "DOUBLE"),
        ("low", "DOUBLE"), ("close", "DOUBLE"), ("volume", "DOUBLE"),
    ),
    "estimates": (
        ("symbol", "VARCHAR"), ("fiscal_period_end", "DATE"), ("period_type", "VARCHAR"),
        ("metric", "VARCHAR"), ("mean", "DOUBLE"), ("high", "DOUBLE"), ("low", "DOUBLE"),
        ("analysts", "INTEGER"), ("as_of", "DATE"),
    ),
    "surprises": (
        ("symbol", "VARCHAR"), ("fiscal_period_end", "DATE"), ("reported_at", "TIMESTAMP"),
        ("eps_actual", "DOUBLE"), ("eps_estimate", "DOUBLE"), ("revenue_actual", "DOUBLE"),
        ("revenue_estimate", "DOUBLE"),
    ),
}  # fmt: skip
SEC_TABLES = ("securities", "facts", "shares", "filings")


def default_data_dir() -> Path:
    """Bundled data: inside the wheel (`cerno/_data/demo`) or the source checkout."""
    packaged = resources.files("cerno") / "_data" / "demo"
    if packaged.is_dir():
        return Path(str(packaged))
    return Path(__file__).resolve().parents[5] / "data" / "demo"


def _cell(value: Any) -> Any:
    if value is None:
        return ""  # NULL (see nullstr below)
    if isinstance(value, datetime):
        return value.astimezone(UTC).replace(tzinfo=None).isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return value


def _lit(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def write_table(path: Path, table: str, rows: Iterable[Row]) -> int:
    """Write rows (dicts keyed by column) to `path` as zstd Parquet, deterministically."""
    columns = SCHEMAS[table]
    names = [c for c, _ in columns]
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp) / f"{table}.csv"
        count = 0
        with staging.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            for row in rows:
                writer.writerow([_cell(row.get(n)) for n in names])
                count += 1
        types = ", ".join(f"'{c}': '{t}'" for c, t in columns)
        con = duckdb.connect()
        try:
            con.execute("SET threads = 1")  # stable row groups → identical files on rebuild
            # COPY takes no bound parameters; paths are ours (temp dir / build output).
            if count:
                source = (
                    f"read_csv({_lit(staging)}, header=false, nullstr='', quote='\"', "
                    f"columns={{{types}}})"
                )
            else:  # the CSV sniffer rejects empty files; write a typed, empty table
                casts = ", ".join(f"CAST(NULL AS {t}) AS {c}" for c, t in columns)
                source = f"(SELECT {casts} WHERE false)"
            con.execute(
                f"COPY (SELECT * FROM {source}) TO {_lit(path)} "  # noqa: S608
                "(FORMAT parquet, COMPRESSION zstd)"
            )
        finally:
            con.close()
    return count


def read_table(path: Path) -> list[Row]:
    con = duckdb.connect()
    try:
        cursor = con.execute("SELECT * FROM read_parquet(?)", [str(path)])
        names = [d[0] for d in cursor.description or ()]
        rows = cursor.fetchall()
    finally:
        con.close()
    out: list[Row] = []
    for raw in rows:
        row = dict(zip(names, raw, strict=True))
        for key, value in row.items():
            if isinstance(value, datetime) and value.tzinfo is None:
                row[key] = value.replace(tzinfo=UTC)
        out.append(row)
    return out


def group_by_symbol(rows: Sequence[Row]) -> dict[str, list[Row]]:
    grouped: dict[str, list[Row]] = {}
    for row in rows:
        grouped.setdefault(row["symbol"], []).append(row)
    return grouped
