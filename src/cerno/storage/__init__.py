# SPDX-License-Identifier: AGPL-3.0-or-later
"""Storage: SQLite (app state) + DuckDB (market data) under one data directory."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from cerno.core.paths import DataDir
from cerno.storage.duck import DuckDB
from cerno.storage.sqlite import create_sqlite_engine, migrate, session_factory


@dataclass(slots=True)
class Storage:
    data_dir: DataDir
    engine: Engine
    sessions: sessionmaker[Session]
    duck: DuckDB

    def check(self) -> dict[str, bool]:
        """Cheap liveness check of both databases."""
        status = {"sqlite": False, "duckdb": False}
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            status["sqlite"] = True
        except Exception:  # noqa: S110 - reported as False
            pass
        try:
            with self.duck.cursor() as cur:
                cur.execute("SELECT 1")
            status["duckdb"] = True
        except Exception:  # noqa: S110 - reported as False
            pass
        return status

    def close(self) -> None:
        self.duck.close()
        self.engine.dispose()


def open_storage(data_dir: DataDir) -> Storage:
    """Create the data dir if needed, open both databases and apply migrations."""
    data_dir.ensure()
    engine = create_sqlite_engine(data_dir.sqlite_path)
    migrate(engine)
    duck = DuckDB(data_dir.duckdb_path)
    duck.migrate()
    return Storage(data_dir, engine, session_factory(engine), duck)


__all__ = ["Storage", "open_storage"]
