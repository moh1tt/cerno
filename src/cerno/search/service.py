# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps the search index in step with the stored universe; falls back to a provider's
search before the first universe sync (P1-05)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable

from cerno.jobs.bars import DEMO, route
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import SearchRequest, SecurityRef, UniverseRequest
from cerno.providers import ProviderLayer
from cerno.providers.builtin.sec_edgar.parse import normalize_symbol
from cerno.providers.router import MissingCapabilityError
from cerno.reference.lists import core_etfs
from cerno.search.index import Entry, Hit, SearchIndex, bundled_aliases
from cerno.storage.duck import DuckDB

FALLBACK_TTL = 3600.0
"""Seconds a provider's universe list is reused before the first sync."""
RECHECK = 10.0
"""Seconds between checks that the universe hasn't changed (one cheap aggregate query)."""


def load_entries(duck: DuckDB) -> list[Entry]:
    aliases = bundled_aliases()
    with duck.cursor() as cur:
        former: dict[str, list[str]] = {}
        for sid, ticker in cur.execute(
            "SELECT h.security_id, h.ticker FROM ticker_history h JOIN security s "
            "ON s.id = h.security_id WHERE h.valid_to IS NOT NULL AND h.ticker <> s.ticker "
            "ORDER BY h.valid_from DESC"
        ).fetchall():
            former.setdefault(sid, []).append(ticker)
        rows = cur.execute(
            "SELECT s.id, s.ticker, i.name, s.exchange, s.type, s.active "
            "FROM security s JOIN issuer i ON i.id = s.issuer_id"
        ).fetchall()
    return [
        Entry(
            symbol=ticker,
            name=name,
            exchange=exchange,
            type=kind,
            active=bool(active),
            aliases=aliases.get(ticker, ()),
            former=tuple(dict.fromkeys(former.get(sid, ()))),
        )
        for sid, ticker, name, exchange, kind, active in rows
    ]


def with_core_etfs(entries: list[Entry]) -> list[Entry]:
    """The bundled core ETFs, where a provider's list lacks them (as the universe sync does)."""
    have = {e.symbol for e in entries}
    aliases = bundled_aliases()
    return entries + [
        Entry(e.ticker, e.name, None, "etf", aliases=aliases.get(e.ticker, ()))
        for e in core_etfs()
        if e.ticker not in have
    ]


def ref_entries(refs: Iterable[SecurityRef], *, etfs: bool = True) -> list[Entry]:
    aliases = bundled_aliases()
    entries = [
        Entry(
            symbol=normalize_symbol(r.symbol),
            name=r.name,
            exchange=r.exchange,
            type=r.security_type,
            active=r.active,
            aliases=aliases.get(normalize_symbol(r.symbol), ()),
        )
        for r in refs
    ]
    return with_core_etfs(entries) if etfs else entries


def _signature(duck: DuckDB) -> tuple[object, ...]:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT (SELECT count(*) FROM security), (SELECT count(*) FROM issuer), "
            "(SELECT coalesce(sum(hash(id, ticker, issuer_id, active, type)), 0) FROM security), "
            "(SELECT coalesce(sum(hash(id, name)), 0) FROM issuer), "
            "(SELECT count(*) FROM ticker_history)"
        ).fetchone()
    return tuple(row or ())


class SearchService:
    def __init__(
        self,
        duck: DuckDB,
        layer: ProviderLayer,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.duck, self.layer, self.clock = duck, layer, clock
        self.index = SearchIndex(())
        self._sig: tuple[object, ...] | None = None
        self._checked = float("-inf")
        self.stored = 0
        """Securities in the stored universe (0 before the first sync)."""
        self._fallback: tuple[float, SearchIndex, str] | None = None
        self._lock = asyncio.Lock()

    def refresh(self, force: bool = False) -> SearchIndex:
        now = self.clock()
        if not force and now - self._checked < RECHECK:
            return self.index
        self._checked = now
        sig = _signature(self.duck)
        if sig != self._sig:
            stored = load_entries(self.duck)
            self.stored = len(stored)
            self.index = SearchIndex(stored)
            self._sig = sig
        return self.index

    async def _universe(self) -> tuple[SearchIndex, str]:
        """Index of a provider's whole list (one cached call), for before the first sync."""
        async with self._lock:
            now = self.clock()
            if self._fallback and now - self._fallback[0] < FALLBACK_TTL:
                return self._fallback[1], self._fallback[2]
            providers = route(self.layer, Capability.REFERENCE_UNIVERSE, background=False)
            result = await self.layer.router.call(
                Capability.REFERENCE_UNIVERSE, UniverseRequest(), providers=providers
            )
            # Like the universe sync: demo is a closed world (real ETFs have no demo prices).
            index = SearchIndex(ref_entries(result.data, etfs=result.provider != DEMO))
            self._fallback = (now, index, result.provider)
            return index, result.provider

    async def search(self, query: str, limit: int) -> tuple[list[Hit], str | None]:
        """Hits and who answered: "local" (stored universe) or a provider id."""
        index = self.refresh()
        if self.stored:
            return index.search(query, limit), "local"
        try:
            fallback, provider = await self._universe()
            return fallback.search(query, limit), provider
        except MissingCapabilityError:
            pass
        # No provider lists a universe: ask one to search, and rank its answer the same way.
        providers = route(self.layer, Capability.REFERENCE_SEARCH, background=False)
        result = await self.layer.router.call(
            Capability.REFERENCE_SEARCH,
            SearchRequest(query=query[:100], limit=limit),
            providers=providers,
        )
        return SearchIndex(ref_entries(result.data, etfs=False)).search(query, limit), (
            result.provider
        )
