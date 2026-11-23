# SPDX-License-Identifier: AGPL-3.0-or-later
"""Data files shipped with Cerno (`data/<name>` in the repo, `cerno/_data/<name>` in a wheel)."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

REPO_DATA = Path(__file__).resolve().parents[3] / "data"


def bundled_data(name: str) -> Path:
    """Directory of a bundled dataset: inside the installed package, else the source checkout."""
    packaged = resources.files("cerno") / "_data" / name
    if packaged.is_dir():
        return Path(str(packaged))
    return REPO_DATA / name
