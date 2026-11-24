# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dataset registry for Data Health (design system §5.10).

Each dataset is one DuckDB table with: how to read its freshness, which column names the
provider, how old it may get before it's stale, and sanity checks that count bad rows.
Checks are cheap aggregate queries; they never return row contents.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from cerno.reference.taxonomy import taxonomy
from cerno.storage.duck import DuckDB


@dataclass(frozen=True, slots=True)
class Check:
    id: str
    label: str
    """What a failing row means, in plain words."""
    where: str
    """SQL predicate selecting bad rows of the dataset's table (constant, never user input)."""


@dataclass(frozen=True, slots=True)
class DatasetSpec:
    id: str
    label: str
    table: str
    description: str
    time_column: str | None = None
    provider_column: str | None = None
    max_age: timedelta | None = None
    """Older than this (by `time_column`) → stale. None: no freshness expectation."""
    checks: tuple[Check, ...] = ()


DAY = timedelta(days=1)


def _unknown_industry() -> Check:
    """Industries no longer in the taxonomy (ids are constants from the bundled file)."""
    ids = ", ".join(f"'{i}'" for i in sorted(taxonomy().industries))
    return Check(
        "unknown_industry",
        "Companies filed under an industry that's not in the taxonomy",
        f"industry IS NOT NULL AND industry NOT IN ({ids})",
    )


_BAD_BAR = Check("bar_shape", "Bars with high below low or a non-positive close", "h < l OR c <= 0")

DATASETS: tuple[DatasetSpec, ...] = (
    DatasetSpec("universe", "Universe", "security", "Listed securities and their tickers."),
    DatasetSpec(
        "classification",
        "Sectors & industries",
        "issuer",
        "Each company's sector and industry, from SEC SIC codes and the open taxonomy.",
        time_column="profiled_at",
        provider_column="profile_provider",
        max_age=120 * DAY,
        checks=(_unknown_industry(),),
    ),
    DatasetSpec(
        "prices",
        "Daily prices",
        "bar_1d",
        "Daily open/high/low/close/volume per security.",
        time_column="date",
        provider_column="provider",
        max_age=4 * DAY,
        checks=(_BAD_BAR,),
    ),
    DatasetSpec(
        "intraday",
        "Intraday prices",
        "bar_1m",
        "1-minute bars for the watched symbols.",
        time_column="ts",
        provider_column="provider",
        max_age=4 * DAY,
        checks=(_BAD_BAR,),
    ),
    DatasetSpec(
        "fundamentals",
        "Fundamentals",
        "fundamental_fact",
        "Financial statement values, point-in-time by filing date.",
        time_column="filed_at",
        provider_column="provider",
        max_age=120 * DAY,
        checks=(
            Check(
                "filed_early",
                "Values filed before their period ended",
                "CAST(filed_at AS DATE) < period_end",
            ),
        ),
    ),
    DatasetSpec(
        "news",
        "News",
        "document",
        "Articles, filings and posts, with sentiment.",
        time_column="ingested_at",
        provider_column="provider",
        max_age=2 * DAY,
        checks=(
            Check(
                "future_dated",
                "Items dated more than a day in the future",
                "published_at > now() + INTERVAL 1 DAY",
            ),
        ),
    ),
    DatasetSpec(
        "sentiment",
        "Sentiment",
        "sentiment_daily",
        "Daily sentiment per company.",
        time_column="date",
        max_age=4 * DAY,
    ),
    DatasetSpec(
        "factors",
        "Factors",
        "factor_score",
        "Factor scores and percentiles.",
        time_column="date",
        max_age=4 * DAY,
        checks=(Check("bad_z", "Scores that aren't finite numbers", "isnan(z) OR isinf(z)"),),
    ),
    DatasetSpec(
        "institutions",
        "Institutional holders",
        "f13_filing",
        "Form 13F holdings reports from SEC's quarterly data sets (opt-in job).",
        time_column="filed_at",
        max_age=200 * DAY,  # a new quarter every 3 months, posted ~2 weeks after it ends
    ),
    DatasetSpec(
        "graph",
        "Graph",
        "relationship",
        "Supply-chain relationships between companies.",
        checks=(
            Check(
                "no_evidence",
                "Relationships without cited evidence",
                "id NOT IN (SELECT relationship_id FROM relationship_evidence)",
            ),
        ),
    ),
)

BY_ID = {d.id: d for d in DATASETS}

Status = Literal["ok", "stale", "failing", "empty"]


@dataclass(frozen=True, slots=True)
class CheckResult:
    id: str
    label: str
    failed: int


@dataclass(frozen=True, slots=True)
class DatasetStats:
    spec: DatasetSpec
    rows: int
    latest: datetime | None
    providers: dict[str, int]
    checks: tuple[CheckResult, ...]
    status: Status


def _as_datetime(epoch_seconds: object) -> datetime | None:
    return datetime.fromtimestamp(float(epoch_seconds), UTC) if epoch_seconds is not None else None  # type: ignore[arg-type]


def inspect(duck: DuckDB, spec: DatasetSpec, now: datetime) -> DatasetStats:
    """Row count, freshness, provider mix and check failures for one dataset."""
    with duck.cursor() as cur:
        # epoch() reads DATE/TIMESTAMP/TIMESTAMPTZ alike (TIMESTAMPTZ objects would need pytz)
        latest_sql = f", epoch(max({spec.time_column}))" if spec.time_column else ", NULL"
        row = cur.execute(f"SELECT count(*){latest_sql} FROM {spec.table}").fetchone()  # noqa: S608 - constant identifiers
        rows, latest = (int(row[0]), _as_datetime(row[1])) if row else (0, None)
        providers: dict[str, int] = {}
        if spec.provider_column and rows:
            for pid, n in cur.execute(
                f"SELECT {spec.provider_column}, count(*) FROM {spec.table} "  # noqa: S608
                f"WHERE {spec.provider_column} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
            ).fetchall():
                providers[str(pid)] = int(n)
        checks = []
        for check in spec.checks:
            failed = 0
            if rows:
                found = cur.execute(
                    f"SELECT count(*) FROM {spec.table} WHERE {check.where}"  # noqa: S608
                ).fetchone()
                failed = int(found[0]) if found else 0
            checks.append(CheckResult(check.id, check.label, failed))
    status: Status
    if not rows:
        status = "empty"
    elif any(c.failed for c in checks):
        status = "failing"
    elif spec.max_age and latest and now - latest > spec.max_age:
        status = "stale"
    else:
        status = "ok"
    return DatasetStats(spec, rows, latest, providers, tuple(checks), status)
