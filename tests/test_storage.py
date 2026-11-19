# SPDX-License-Identifier: AGPL-3.0-or-later
from pathlib import Path

import duckdb
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from cerno.core.paths import SUBDIRS, DataDir
from cerno.storage import open_storage
from cerno.storage.duck import DuckDB, load_migrations
from cerno.storage.models import Base

MARKET_TABLES = {
    "issuer",
    "security",
    "ticker_history",
    "bar_1d",
    "bar_1m",
    "fundamental_fact",
    "factor_score",
    "document",
    "doc_entity",
    "event",
    "sentiment_daily",
    "relationship",
    "relationship_evidence",
    "exposure_precomputed",
}


def test_open_storage_creates_layout_and_schemas(tmp_path: Path) -> None:
    data = DataDir(tmp_path / "cerno")
    storage = open_storage(data)
    try:
        for name in SUBDIRS:
            assert (data.root / name).is_dir()
        assert data.sqlite_path.is_file()
        assert data.duckdb_path.is_file()
        assert set(Base.metadata.tables) <= set(inspect(storage.engine).get_table_names())
        with storage.duck.cursor() as cur:
            tables = {row[0] for row in cur.execute("SHOW TABLES").fetchall()}
        assert tables >= MARKET_TABLES
        assert storage.check() == {"sqlite": True, "duckdb": True}
    finally:
        storage.close()


def test_storage_reopens_without_reapplying_migrations(tmp_path: Path) -> None:
    data = DataDir(tmp_path / "cerno")
    open_storage(data).close()
    storage = open_storage(data)
    try:
        assert storage.duck.migrate() == []
    finally:
        storage.close()


def test_sqlite_migrations_match_models(tmp_path: Path) -> None:
    """Fails if a model changed without a new Alembic revision."""
    storage = open_storage(DataDir(tmp_path / "cerno"))
    try:
        with storage.engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        assert diff == []
    finally:
        storage.close()


def test_duckdb_migrations_are_ordered_and_unique() -> None:
    migrations = load_migrations()
    versions = [m.version for m in migrations]
    assert versions == sorted(set(versions))
    assert versions[0] == 1


def test_failed_duckdb_migration_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cerno.storage import duck as duck_module

    bad = duck_module.Migration(1, "0001_bad.sql", "CREATE TABLE ok_t (x INT); SELECT * FROM nope;")
    monkeypatch.setattr(duck_module, "load_migrations", lambda: [bad])
    db = DuckDB(tmp_path / "m.duckdb")
    try:
        with pytest.raises(duckdb.Error):
            db.migrate()
        assert db.applied_versions() == set()
        with db.cursor() as cur:
            tables = {row[0] for row in cur.execute("SHOW TABLES").fetchall()}
        assert "ok_t" not in tables
    finally:
        db.close()
