# SPDX-License-Identifier: AGPL-3.0-or-later
"""Layout of the single user data directory (`$CERNO_DATA_DIR`, default `~/.cerno`).

Everything Cerno stores lives here, so backup = copy one folder.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from pathlib import Path

SUBDIRS = ("parquet", "vectors", "docs", "models", "notes", "logs")


@dataclass(frozen=True, slots=True)
class DataDir:
    root: Path

    @property
    def sqlite_path(self) -> Path:
        return self.root / "cerno.sqlite"

    @property
    def duckdb_path(self) -> Path:
        return self.root / "market.duckdb"

    def sub(self, name: str) -> Path:
        if name not in SUBDIRS:
            raise ValueError(f"unknown data subdirectory: {name}")
        return self.root / name

    def ensure(self) -> DataDir:
        """Create the directory tree (owner-only permissions on the root)."""
        self.root.mkdir(parents=True, exist_ok=True)
        # Some bind mounts (Docker Desktop, network shares) refuse chmod.
        with contextlib.suppress(OSError):
            self.root.chmod(0o700)
        for name in SUBDIRS:
            (self.root / name).mkdir(exist_ok=True)
        return self
