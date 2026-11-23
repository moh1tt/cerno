# SPDX-License-Identifier: AGPL-3.0-or-later
"""`sync_universe`: the list of companies (issuers) and their listed securities (MD-10…MD-12).

Identity rules:
- `issuer_id` comes from the SEC CIK (`iss_0000320193`), so share classes of one company
  (GOOG/GOOGL, BRK-A/BRK-B) share an issuer. Without a CIK, a ticker already on file keeps
  its issuer; otherwise a new opaque id is minted.
- `security_id` is opaque and minted once. A ticker change keeps the security (FB → META):
  when an issuer loses exactly one ticker and gains exactly one in the same sync, it's a
  rename, recorded in `ticker_history`.
- Securities missing from a full list are delisted, unless the list shrank suspiciously
  (a fallback provider with a partial list must never delist the market).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

import duckdb

from cerno.plugin_sdk.schemas import SecurityRef
from cerno.storage.duck import DuckDB

MIN_SHARE_FOR_DELISTING = 0.9
"""Only delist when the new list has at least this share of the active securities."""


def issuer_id_for_cik(cik: str) -> str:
    return f"iss_{int(cik):010d}"


def new_issuer_id() -> str:
    return f"iss_x{uuid.uuid4().hex[:12]}"


def new_security_id() -> str:
    return f"sec_{uuid.uuid4().hex[:12]}"


@dataclass(frozen=True, slots=True)
class Existing:
    id: str
    issuer_id: str
    ticker: str
    active: bool


@dataclass(frozen=True, slots=True)
class IssuerRow:
    id: str
    name: str
    cik: str | None


@dataclass(frozen=True, slots=True)
class SecurityRow:
    id: str
    issuer_id: str
    ticker: str
    exchange: str | None
    type: str | None
    figi: str | None


@dataclass(slots=True)
class UniversePlan:
    issuers: list[IssuerRow] = field(default_factory=list)
    upserts: list[SecurityRow] = field(default_factory=list)
    """New, renamed, reactivated or updated securities (all end up active)."""
    added: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str, str]] = field(default_factory=list)
    """(security_id, old ticker, new ticker)."""
    delisted: list[str] = field(default_factory=list)
    delisting_skipped: int = 0
    """Securities that would have been delisted, kept because the list looked partial."""

    def summary(self, issuers: int) -> str:
        parts = [f"{issuers:,} companies"]
        if self.added:
            parts.append(f"{len(self.added):,} new")
        if self.renamed:
            parts.append(f"{len(self.renamed):,} renamed")
        if self.delisted:
            parts.append(f"{len(self.delisted):,} delisted")
        if self.delisting_skipped:
            parts.append(f"list looked partial, kept {self.delisting_skipped:,} not listed")
        return " · ".join(parts)


def plan_universe(
    existing: Iterable[Existing],
    refs: Iterable[SecurityRef],
    *,
    mint_issuer: Callable[[], str] = new_issuer_id,
    mint_security: Callable[[], str] = new_security_id,
) -> UniversePlan:
    """Work out inserts, renames and delistings; pure, so it's tested without a database."""
    current = list(existing)
    active_by_ticker = {e.ticker: e for e in current if e.active}
    by_issuer: dict[str, list[Existing]] = defaultdict(list)
    for e in current:
        by_issuer[e.issuer_id].append(e)

    plan = UniversePlan()
    feed: dict[str, dict[str, SecurityRef]] = defaultdict(dict)
    names: dict[str, IssuerRow] = {}
    for ref in refs:
        symbol = ref.symbol.strip().upper()
        if not symbol:
            continue
        if ref.cik:
            issuer = issuer_id_for_cik(ref.cik)
        elif symbol in active_by_ticker:
            issuer = active_by_ticker[symbol].issuer_id
        else:
            issuer = mint_issuer()
        feed[issuer].setdefault(symbol, ref)
        if issuer not in names:
            cik = f"{int(ref.cik):010d}" if ref.cik else None
            names[issuer] = IssuerRow(issuer, ref.name, cik)
    plan.issuers = list(names.values())

    def row(sec_id: str, issuer: str, symbol: str, ref: SecurityRef) -> SecurityRow:
        return SecurityRow(sec_id, issuer, symbol, ref.exchange, ref.security_type, ref.figi)

    gone: list[Existing] = []
    for issuer, tickers in feed.items():
        mine = by_issuer.get(issuer, [])
        known = {e.ticker: e for e in sorted(mine, key=lambda e: not e.active)}  # active wins
        new = [t for t in tickers if t not in known]
        lost = [e for e in mine if e.active and e.ticker not in tickers]
        for symbol, ref in tickers.items():
            if symbol in known:
                plan.upserts.append(row(known[symbol].id, issuer, symbol, ref))
        if len(new) == 1 and len(lost) == 1:
            old = lost[0]
            plan.upserts.append(row(old.id, issuer, new[0], tickers[new[0]]))
            plan.renamed.append((old.id, old.ticker, new[0]))
            continue
        for symbol in new:
            sec_id = mint_security()
            plan.upserts.append(row(sec_id, issuer, symbol, tickers[symbol]))
            plan.added.append(sec_id)
        gone.extend(lost)
    gone.extend(e for e in current if e.active and e.issuer_id not in feed)

    listed = sum(len(t) for t in feed.values())
    active = sum(1 for e in current if e.active)
    if active and listed < MIN_SHARE_FOR_DELISTING * active:
        plan.delisting_skipped = len(gone)
    else:
        plan.delisted = [e.id for e in gone]
    return plan


def load_existing(duck: DuckDB) -> list[Existing]:
    with duck.cursor() as cur:
        rows = cur.execute("SELECT id, issuer_id, ticker, active FROM security").fetchall()
    return [Existing(str(r[0]), str(r[1]), str(r[2]), bool(r[3])) for r in rows]


CHUNK = 400
"""Rows per multi-row INSERT (row-by-row executemany is ~100x slower in DuckDB)."""


def _stage(
    cur: duckdb.DuckDBPyConnection, table: str, columns: str, rows: list[tuple[object, ...]]
) -> None:
    """Load rows into a fresh temp table (temp tables are private to this cursor)."""
    cur.execute(f"CREATE OR REPLACE TEMP TABLE {table} ({columns})")
    width = columns.count(",") + 1
    for start in range(0, len(rows), CHUNK):
        chunk = rows[start : start + CHUNK]
        values = ", ".join(["(" + ", ".join("?" * width) + ")"] * len(chunk))
        cur.execute(
            f"INSERT INTO {table} VALUES {values}",  # noqa: S608 - placeholders only
            [v for r in chunk for v in r],
        )


def apply_plan(duck: DuckDB, plan: UniversePlan, today: date) -> None:
    """Write a plan in one transaction: stage rows, then one set-based statement per table."""
    renamed = {sec_id for sec_id, _, _ in plan.renamed}
    added = set(plan.added)

    def kind(sec_id: str) -> str:
        return "added" if sec_id in added else "renamed" if sec_id in renamed else "kept"

    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            _stage(
                cur,
                "stage_issuer",
                "id VARCHAR, name VARCHAR, cik VARCHAR",
                [(i.id, i.name, i.cik) for i in plan.issuers],
            )
            cur.execute(
                "INSERT INTO issuer (id, name, cik) SELECT id, name, cik FROM stage_issuer "
                "ON CONFLICT (id) DO UPDATE SET name = excluded.name, "
                "cik = coalesce(excluded.cik, issuer.cik)"
            )
            _stage(
                cur,
                "stage_security",
                "id VARCHAR, issuer_id VARCHAR, figi VARCHAR, ticker VARCHAR, exchange VARCHAR, "
                "type VARCHAR, kind VARCHAR",
                [
                    (s.id, s.issuer_id, s.figi, s.ticker, s.exchange, s.type, kind(s.id))
                    for s in plan.upserts
                ],
            )
            cur.execute(
                "INSERT INTO security (id, issuer_id, figi, ticker, exchange, type, active, "
                "listed_at) SELECT id, issuer_id, figi, ticker, exchange, type, TRUE, "
                "CASE WHEN kind = 'added' THEN ?::DATE END FROM stage_security "
                "ON CONFLICT (id) DO UPDATE SET issuer_id = excluded.issuer_id, "
                "ticker = excluded.ticker, "
                "exchange = coalesce(excluded.exchange, security.exchange), "
                "type = coalesce(excluded.type, security.type), "
                "figi = coalesce(excluded.figi, security.figi), "
                "active = TRUE, delisted_at = NULL",
                [today],
            )
            # Ticker history: close the old row on renames, open one for new and renamed.
            cur.execute(
                "UPDATE ticker_history SET valid_to = ? WHERE valid_to IS NULL AND valid_from < ? "
                "AND security_id IN (SELECT id FROM stage_security WHERE kind = 'renamed')",
                [today, today],
            )
            cur.execute(
                "INSERT INTO ticker_history (security_id, ticker, valid_from) "
                "SELECT id, ticker, ?::DATE FROM stage_security WHERE kind <> 'kept' "
                "ON CONFLICT (security_id, valid_from) DO UPDATE SET ticker = excluded.ticker, "
                "valid_to = NULL",
                [today],
            )
            if plan.delisted:
                _stage(cur, "stage_delisted", "id VARCHAR", [(i,) for i in plan.delisted])
                cur.execute(
                    "UPDATE security SET active = FALSE, delisted_at = ? "
                    "WHERE id IN (SELECT id FROM stage_delisted)",
                    [today],
                )
                cur.execute(
                    "UPDATE ticker_history SET valid_to = ? WHERE valid_to IS NULL "
                    "AND security_id IN (SELECT id FROM stage_delisted)",
                    [today],
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
