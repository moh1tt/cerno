# SPDX-License-Identifier: AGPL-3.0-or-later
"""In-memory security search over the stored universe (P1-05).

Ranking, best first: exact ticker → alias (brand name or former ticker) → company name
equal to the query → ticker or name prefix → every query word starts a name word → name
substring. Within a class, S&P 500 members and core ETFs come first, then other active
common stocks and ETFs, then other security types, then delisted listings.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import IntEnum
from functools import cache

from cerno.core.bundled import bundled_data
from cerno.providers.builtin.sec_edgar.parse import normalize_symbol
from cerno.reference.lists import core_etfs, sp500

# Words that say what kind of entity a name is, not which one ("Apple Inc." → APPLE).
SUFFIXES = frozenset({
    "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "COS", "LTD", "LIMITED",
    "PLC", "LLC", "LP", "HOLDINGS", "HOLDING", "GROUP", "SA", "NV", "AG", "SE",
    "THE", "DEL", "DE", "NEW", "CL", "CLASS", "COM",
})  # fmt: skip
COMMON_TYPES = frozenset({None, "common", "etf", "adr"})
_NON_WORD = re.compile(r"[^A-Z0-9]+")


class Match(IntEnum):
    TICKER = 0
    ALIAS = 1
    NAME = 2
    PREFIX = 3
    WORDS = 4
    SUBSTRING = 5


def words(text: str) -> tuple[str, ...]:
    """Upper-case alphanumeric words; "&" and punctuation split ("AT&T" → AT, T)."""
    return tuple(w for w in _NON_WORD.split(text.upper()) if w)


def core_words(name: str) -> tuple[str, ...]:
    """Name words without entity suffixes; the full words if nothing else is left."""
    all_words = words(name)
    core = tuple(w for w in all_words if w not in SUFFIXES)
    return core or all_words


@dataclass(frozen=True, slots=True)
class Entry:
    symbol: str
    name: str
    exchange: str | None = None
    type: str | None = None
    active: bool = True
    aliases: tuple[str, ...] = ()
    """Brand names (`data/universe/aliases.csv`)."""
    former: tuple[str, ...] = ()
    """Former tickers."""


@dataclass(frozen=True, slots=True)
class Hit:
    entry: Entry
    match: Match
    note: str | None = None
    """Why it matched when that isn't visible: "formerly FB", "Google"."""
    sub: int = 0
    """Order inside a match class after popularity (ticker prefix before name prefix)."""


@dataclass(slots=True)
class _Row:
    entry: Entry
    tier: int
    core: tuple[str, ...]
    joined: str
    alias_words: tuple[tuple[str, tuple[str, ...]], ...] = field(default=())


@cache
def bundled_aliases() -> dict[str, tuple[str, ...]]:
    """Ticker → aliases from `data/universe/aliases.csv`."""
    out: dict[str, list[str]] = {}
    with (bundled_data("universe") / "aliases.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(normalize_symbol(row["ticker"]), []).append(row["alias"].strip())
    return {k: tuple(v) for k, v in out.items()}


@cache
def popular() -> frozenset[str]:
    return frozenset(m.ticker for m in sp500()) | frozenset(e.ticker for e in core_etfs())


def _tier(entry: Entry) -> int:
    if not entry.active:
        return 3
    if entry.symbol in popular():
        return 0
    return 1 if entry.type in COMMON_TYPES else 2


def _starts(name: Sequence[str], query: Sequence[str]) -> bool:
    """Leading name words equal the query words, the last one as a prefix."""
    if len(query) > len(name):
        return False
    *head, last = query
    return all(a == b for a, b in zip(name, head, strict=False)) and name[len(head)].startswith(
        last
    )


def _all_prefix(name: Sequence[str], query: Sequence[str]) -> bool:
    return all(any(w.startswith(q) for w in name) for q in query)


class SearchIndex:
    def __init__(self, entries: Iterable[Entry]) -> None:
        self.rows = [
            _Row(
                entry=e,
                tier=_tier(e),
                core=core_words(e.name),
                joined=" " + " ".join(words(e.name)),
                alias_words=tuple((a, core_words(a)) for a in e.aliases),
            )
            for e in entries
        ]
        self.rows.sort(key=lambda r: (r.tier, len(r.entry.symbol), r.entry.symbol))

    def __len__(self) -> int:
        return len(self.rows)

    def _match(self, row: _Row, sym: str, q: tuple[str, ...], qj: str) -> Hit | None:
        e = row.entry
        if e.symbol == sym:
            return Hit(e, Match.TICKER)
        if sym in e.former:
            return Hit(e, Match.ALIAS, f"formerly {sym}")
        for alias, aw in row.alias_words:
            if aw == q:
                return Hit(e, Match.ALIAS, alias)
        if row.core == q:
            return Hit(e, Match.NAME)
        if sym and e.symbol.startswith(sym):
            return Hit(e, Match.PREFIX)
        if _starts(row.core, q):
            return Hit(e, Match.PREFIX, sub=1)
        if _all_prefix(row.core, q):
            return Hit(e, Match.WORDS)
        for alias, aw in row.alias_words:
            if _starts(aw, q):
                return Hit(e, Match.WORDS, alias)
        if len(qj) >= 3 and qj in row.joined:
            return Hit(e, Match.SUBSTRING)
        return None

    def search(self, query: str, limit: int = 10) -> list[Hit]:
        q = core_words(query)
        if not q:
            return []
        compact = query.strip()
        # Only a single token can be a ticker ("brk b" and "brk.b" both are).
        sym = (
            normalize_symbol(re.sub(r"\s+", "-", compact))
            if len(q) <= 2 and len(compact) <= 10
            else ""
        )
        qj = " ".join(words(query))
        best: list[tuple[int, int, Hit]] = []
        # Word starts only, unless the query is long enough for a substring match.
        first = q[0] if len(qj) >= 3 else " " + q[0]
        for order, row in enumerate(self.rows):  # rows are in tie-break order already
            # Every name match contains the first query word; skip the rest cheaply.
            if (
                first not in row.joined
                and not (sym and row.entry.symbol.startswith(sym))
                and not row.alias_words
                and not row.entry.former
            ):
                continue
            hit = self._match(row, sym, q, qj)
            if hit is not None:
                best.append((hit.match, order, hit))
        best.sort(key=lambda t: (t[0], self.rows[t[1]].tier, t[2].sub, t[1]))
        return [h for _, _, h in best[:limit]]
