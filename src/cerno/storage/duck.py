# SPDX-License-Identifier: AGPL-3.0-or-later
"""DuckDB connection manager for market data, with ordered SQL migrations.

Migrations are `duckdb_migrations/NNNN_name.sql`, applied once each inside a
transaction and recorded in `schema_migrations`. Never edit an applied file;
add a new one.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import duckdb

_MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    sql: str


def load_migrations() -> list[Migration]:
    package = resources.files("cerno.storage") / "duckdb_migrations"
    migrations: list[Migration] = []
    for entry in package.iterdir():
        match = _MIGRATION_NAME.match(entry.name)
        if match:
            migrations.append(Migration(int(match.group(1)), entry.name, entry.read_text("utf-8")))
    migrations.sort(key=lambda m: m.version)
    versions = [m.version for m in migrations]
    if len(set(versions)) != len(versions):
        raise RuntimeError(f"duplicate DuckDB migration versions: {versions}")
    return migrations


class DuckDB:
    """One DuckDB database file shared by the process; use `cursor()` per task/thread."""

    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self._conn = duckdb.connect(self.path)
        self._lock = threading.Lock()
        self._idle = threading.Condition()
        self._open = 0

    @contextmanager
    def cursor(self) -> Iterator[duckdb.DuckDBPyConnection]:
        with self._idle:
            self._open += 1
        cur = self._conn.cursor()
        try:
            yield cur
        finally:
            cur.close()
            with self._idle:
                self._open -= 1
                self._idle.notify_all()

    def applied_versions(self) -> set[int]:
        with self.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
                "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            return {
                row[0] for row in cur.execute("SELECT version FROM schema_migrations").fetchall()
            }

    def migrate(self) -> list[str]:
        """Apply pending migrations; returns the names applied."""
        applied_now: list[str] = []
        with self._lock:
            done = self.applied_versions()
            for migration in load_migrations():
                if migration.version in done:
                    continue
                with self.cursor() as cur:
                    cur.execute("BEGIN TRANSACTION")
                    try:
                        cur.execute(migration.sql)
                        cur.execute(
                            "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
                            [migration.version, migration.name],
                        )
                        cur.execute("COMMIT")
                    except Exception:
                        cur.execute("ROLLBACK")
                        raise
                applied_now.append(migration.name)
        return applied_now

    def close(self, timeout: float = 30.0) -> None:
        """Close once in-flight cursors finish (a job's worker thread may still be writing
        when the app shuts down; cancelling the task doesn't stop the thread)."""
        with self._idle:
            self._idle.wait_for(lambda: self._open == 0, timeout=timeout)
        self._conn.close()
