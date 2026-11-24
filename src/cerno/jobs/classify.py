# SPDX-License-Identifier: AGPL-3.0-or-later
"""`classify_issuers`: sector and industry for each company (MD-13).

1. Re-apply the taxonomy to every issuer: overrides by CIK, then stored SIC codes. Free,
   so taxonomy fixes shipped in an update take effect on the next run.
2. Fetch profiles (SIC code, country) for issuers never profiled or profiled more than
   `STALE_AFTER` ago, at most `MAX_PER_RUN` per run: S&P 500 and watched companies first,
   the rest of the market over the following daily runs.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from cerno.jobs.universe import stage_rows
from cerno.plugin_sdk.schemas import Profile
from cerno.reference.lists import SP500
from cerno.reference.taxonomy import Taxonomy
from cerno.storage.duck import DuckDB

STALE_AFTER = timedelta(days=90)
MAX_PER_RUN = 1000
SIC_PROVIDERS = ("sec_edgar", "polygon", "demo")
"""Providers whose `reference.profile` carries a SIC code, in the order to ask them.
SEC first: free, 10 requests/s, and the source of the codes."""


@dataclass(frozen=True, slots=True)
class Pending:
    issuer_id: str
    ticker: str


@dataclass(frozen=True, slots=True)
class IssuerClass:
    id: str
    sector: str | None
    industry: str | None
    classified_by: str | None


@dataclass(frozen=True, slots=True)
class Profiled:
    issuer_id: str
    sic: str | None
    country: str | None
    provider: str
    description: str | None = None
    website: str | None = None
    employees: int | None = None
    ipo_date: date | None = None

    @classmethod
    def of(cls, issuer_id: str, profile: Profile, provider: str) -> Profiled:
        return cls(
            issuer_id, profile.sic, profile.country, provider, profile.description,
            profile.website, profile.employees, profile.ipo_date,
        )  # fmt: skip


def reclassify(
    taxonomy: Taxonomy, issuers: Iterable[tuple[str, str | None, str | None]]
) -> list[IssuerClass]:
    """(id, cik, sic) → the classification each issuer should have now."""
    out = []
    for issuer_id, cik, sic in issuers:
        c = taxonomy.classify(cik=cik, sic=sic)
        out.append(
            IssuerClass(issuer_id, c.sector_id, c.industry_id, c.by.value)
            if c
            else IssuerClass(issuer_id, None, None, None)
        )
    return out


def load_for_reclassify(duck: DuckDB) -> list[tuple[str, str | None, str | None]]:
    with duck.cursor() as cur:
        # Issuers not profiled yet are classified when their profile arrives.
        rows = cur.execute(
            "SELECT id, cik, sic FROM issuer WHERE profiled_at IS NOT NULL"
        ).fetchall()
    return [(str(r[0]), r[1], r[2]) for r in rows]


def write_classes(duck: DuckDB, classes: Sequence[IssuerClass]) -> int:
    """Store classifications; returns how many issuers changed."""
    with duck.cursor() as cur:
        cur.execute("BEGIN TRANSACTION")
        try:
            stage_rows(
                cur,
                "stage_class",
                "id VARCHAR, sector VARCHAR, industry VARCHAR, classified_by VARCHAR",
                [(c.id, c.sector, c.industry, c.classified_by) for c in classes],
            )
            changed = cur.execute(
                "UPDATE issuer SET sector = st.sector, industry = st.industry, "
                "classified_by = st.classified_by FROM stage_class st "
                "WHERE issuer.id = st.id AND (issuer.sector IS DISTINCT FROM st.sector "
                "OR issuer.industry IS DISTINCT FROM st.industry "
                "OR issuer.classified_by IS DISTINCT FROM st.classified_by)"
            ).fetchone()
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
    return int(changed[0]) if changed else 0


def pending(
    duck: DuckDB, now: datetime, *, watched: Sequence[str] = (), limit: int = MAX_PER_RUN
) -> tuple[list[Pending], int]:
    """Issuers due a profile fetch, most wanted first, and how many are due in total.

    ETF-only issuers are skipped (no SIC to find). Each issuer is looked up by one of its
    active tickers (the shortest, so `GOOG` before `GOOGL`; SEC resolves either).
    """
    due = (
        "FROM issuer i JOIN security s ON s.issuer_id = i.id AND s.active "
        "AND coalesce(s.type, '') <> 'etf' "
        "LEFT JOIN index_member m ON m.security_id = s.id AND m.index_id = ? "
        "AND m.valid_to IS NULL "
        "WHERE i.profiled_at IS NULL OR i.profiled_at < ? "
    )
    stale = now - STALE_AFTER
    with duck.cursor() as cur:
        total = cur.execute(
            f"SELECT count(DISTINCT i.id) {due}",
            [SP500, stale],
        ).fetchone()
        rows = cur.execute(
            "SELECT i.id, first(s.ticker ORDER BY length(s.ticker), s.ticker) AS ticker, "
            "max(CASE WHEN list_contains(?, s.ticker) THEN 2 "
            "WHEN m.security_id IS NOT NULL THEN 1 ELSE 0 END) AS priority "
            f"{due}"
            # Never-profiled first, then the stalest. (Not selected: TIMESTAMPTZ results
            # would need pytz.)
            "GROUP BY i.id "
            "ORDER BY priority DESC, any_value(i.profiled_at) NULLS FIRST, ticker LIMIT ?",
            [list(watched), SP500, stale, limit],
        ).fetchall()
    return [Pending(str(r[0]), str(r[1])) for r in rows], int(total[0]) if total else 0


def write_profiles(
    duck: DuckDB, profiles: Sequence[Profiled], taxonomy: Taxonomy, now: datetime
) -> None:
    """Store fetched SIC/country and the resulting classification.

    A profile without a SIC keeps the stored one (a fallback provider may lack it).
    """
    with duck.cursor() as cur:
        stored = {
            str(r[0]): (r[1], r[2])
            for r in cur.execute(
                "SELECT id, cik, sic FROM issuer WHERE list_contains(?, id)",
                [[p.issuer_id for p in profiles]],
            ).fetchall()
        }
        rows = []
        for p in profiles:
            cik, old_sic = stored.get(p.issuer_id, (None, None))
            sic = p.sic or old_sic
            c = taxonomy.classify(cik=cik, sic=sic)
            rows.append(
                (
                    p.issuer_id,
                    sic,
                    p.country,
                    p.provider,
                    c.sector_id if c else None,
                    c.industry_id if c else None,
                    c.by.value if c else None,
                    p.description,
                    p.website,
                    p.employees,
                    p.ipo_date,
                )
            )
        cur.execute("BEGIN TRANSACTION")
        try:
            stage_rows(
                cur,
                "stage_profile",
                "id VARCHAR, sic VARCHAR, country VARCHAR, provider VARCHAR, sector VARCHAR, "
                "industry VARCHAR, classified_by VARCHAR, description VARCHAR, website VARCHAR, "
                "employees BIGINT, ipo_date DATE",
                rows,
            )
            cur.execute(
                "UPDATE issuer SET sic = st.sic, country = coalesce(st.country, issuer.country), "
                "profile_provider = st.provider, profiled_at = ?, sector = st.sector, "
                "industry = st.industry, classified_by = st.classified_by, "
                "description = coalesce(st.description, issuer.description), "
                "website = coalesce(st.website, issuer.website), "
                "employees = coalesce(st.employees, issuer.employees), "
                "ipo_date = coalesce(st.ipo_date, issuer.ipo_date) "
                "FROM stage_profile st WHERE issuer.id = st.id",
                [now],
            )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


def mark_profiled(
    duck: DuckDB, issuer_ids: Sequence[str], provider: str | None, now: datetime
) -> None:
    """Profile looked up but not found anywhere: don't ask again until it goes stale."""
    if not issuer_ids:
        return
    with duck.cursor() as cur:
        cur.execute(
            "UPDATE issuer SET profiled_at = ?, profile_provider = ? WHERE list_contains(?, id)",
            [now, provider, list(issuer_ids)],
        )
