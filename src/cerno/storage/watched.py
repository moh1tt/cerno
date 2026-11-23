# SPDX-License-Identifier: AGPL-3.0-or-later
"""Symbols the user follows: watchlists and portfolio transactions."""

from __future__ import annotations

from sqlalchemy import select

from cerno.storage import Storage
from cerno.storage.models import Txn, WatchlistItem


def watched_symbols(storage: Storage) -> list[str]:
    """Symbols on watchlists or in portfolios, sorted and de-duplicated."""
    with storage.sessions() as session:
        symbols = list(session.scalars(select(WatchlistItem.symbol)).all())
        symbols += session.scalars(select(Txn.symbol).distinct()).all()
    return sorted({s.strip().upper() for s in symbols})
