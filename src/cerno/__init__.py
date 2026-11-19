# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cerno — open-source, self-hosted investment research terminal."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("cerno-terminal")
except PackageNotFoundError:  # pragma: no cover - running from a source tree without install
    __version__ = "0.0.0"

__all__ = ["__version__"]
