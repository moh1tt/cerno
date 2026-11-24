# SPDX-License-Identifier: AGPL-3.0-or-later
"""Standardized financial statements, point-in-time (MD-40, MD-42, MD-44)."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.fundamentals.concept_map import Statement, concept_map
from cerno.fundamentals.export import to_csv, to_xlsx
from cerno.fundamentals.store import Basis, Cell, Table, View, shares_history, statement_table
from cerno.jobs.fundamentals import Company, fetch_one, report_due
from cerno.plugin_sdk.capabilities import Capability
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.quant import statements as qs
from cerno.securities.resolve import resolve
from cerno.storage import Storage
from cerno.storage.duck import DuckDB

ExportFormat = Literal["csv", "xlsx"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

router = APIRouter(prefix="/api/v1", tags=["fundamentals"])
NEW_YORK = ZoneInfo("America/New_York")
NEEDS = [Capability.FUNDAMENTALS_FACTS_ASREPORTED]


class FundamentalCell(BaseModel):
    value: float
    filed_at: datetime = Field(description="When this value became public (latest filing).")
    first_filed_at: datetime = Field(description="When this period was first reported.")
    accession: str | None = None
    form: str | None = None
    source: str = Field(description='XBRL concept the value came from, or "derived".')
    provider: str
    restated: bool = Field(description="Differs from the value first reported.")
    derived: bool = Field(description="Computed (e.g. Q4 = year - Q1..Q3), not reported.")


class FundamentalRow(BaseModel):
    item: str
    label: str
    unit: str
    note: str | None = None
    values: list[FundamentalCell | None] = Field(description="One per period, newest first.")
    yoy: list[float | None] = Field(
        description="Change vs the period ending a year earlier (metric `yoy_change`)."
    )
    common_size: list[float | None] = Field(
        description="Share of revenue (income, cash flow) or of total assets (balance sheet), "
        "metric `common_size`."
    )


class FundamentalPeriod(BaseModel):
    end: date
    start: date | None = Field(default=None, description="None for balance-sheet instants.")


class SharesPoint(BaseModel):
    as_of: date
    shares: float


class FundamentalsTable(BaseModel):
    symbol: str
    issuer_id: str
    statement: Statement
    period: View
    basis: Basis
    as_of: datetime
    periods: list[FundamentalPeriod]
    rows: list[FundamentalRow]
    shares_outstanding: list[SharesPoint] = Field(
        description="Cover-page shares outstanding (dei), oldest first."
    )


def _cell(c: Cell) -> FundamentalCell:
    return FundamentalCell(
        value=c.value, filed_at=c.filed_at, first_filed_at=c.first_filed_at,
        accession=c.accession, form=c.form, source=c.source, provider=c.provider,
        restated=c.restated, derived=c.derived,
    )  # fmt: skip


def _issuer(duck: DuckDB, symbol: str) -> tuple[str, str, datetime | None, str | None] | None:
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT s.issuer_id, s.ticker, epoch(i.fundamentals_at), i.fundamentals_provider "
            "FROM security s JOIN issuer i ON i.id = s.issuer_id WHERE s.ticker = ? "
            "ORDER BY s.active DESC LIMIT 1",
            [symbol.strip().upper()],
        ).fetchone()
    if row is None:
        return None
    fetched = datetime.fromtimestamp(float(row[2]), UTC) if row[2] is not None else None
    return str(row[0]), str(row[1]), fetched, row[3]


AsOf = Annotated[date | None, Query(description="Only filings public by the end of this day (ET).")]
BasisQuery = Annotated[
    Basis,
    Query(
        description="`latest`: restatements applied (standardized); `original`: each period "
        "as first reported."
    ),
]


def _values(table: Table, item: str) -> list[float | None]:
    return [c.value if c else None for c in table.rows.get(item, [])]


def _base(
    duck: DuckDB,
    issuer_id: str,
    statement: Statement,
    period: View,
    cutoff: datetime,
    limit: int,
    basis: Basis,
    table: Table,
) -> list[float | None]:
    """Common-size denominator per column: total assets, or revenue of the same period."""
    if statement is Statement.BALANCE:
        return _values(table, "total_assets")
    if statement is Statement.INCOME:
        return _values(table, "revenue")
    income = statement_table(
        duck, issuer_id, concept_map(), Statement.INCOME, period, cutoff, limit, basis
    )
    by_end = dict(zip((p.end for p in income.periods), _values(income, "revenue"), strict=True))
    return [by_end.get(p.end) for p in table.periods]  # fmt: skip


async def _load(
    request: Request,
    symbol: str,
    statement: Statement,
    period: View,
    as_of: date | None,
    limit: int,
    basis: Basis,
) -> Envelope[FundamentalsTable]:
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    resolved = await resolve(layer, storage.duck, symbol, datetime.now(UTC))
    found = await asyncio.to_thread(_issuer, storage.duck, resolved.ticker) if resolved else None
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    issuer_id, ticker, fetched_at, provider = found
    now = datetime.now(UTC)
    # Never fetched, or filed a report since: get it now (one call), then answer.
    if fetched_at is None or await asyncio.to_thread(report_due, storage.duck, issuer_id, now):
        try:
            got = await fetch_one(layer, storage.duck, Company(issuer_id, ticker), now)
            fetched_at, provider = now, got[0] if got else None
        except (MissingCapabilityError, AllProvidersFailedError):
            pass  # empty table; meta says what's missing
    cutoff = (
        datetime.combine(as_of, time(23, 59, 59), NEW_YORK).astimezone(UTC)
        if as_of
        else datetime.now(UTC)
    )
    cmap = concept_map()
    # A year of extra columns so the oldest shown period has a YoY base.
    extra = 1 if period is View.ANNUAL else 4
    table = await asyncio.to_thread(
        statement_table, storage.duck, issuer_id, cmap, statement, period, cutoff,
        limit + extra, basis,
    )  # fmt: skip
    base = await asyncio.to_thread(
        _base, storage.duck, issuer_id, statement, period, cutoff, limit + extra, basis, table
    )
    shares = await asyncio.to_thread(shares_history, storage.duck, issuer_id, cutoff)
    ends = [p.end for p in table.periods]
    rows = [
        FundamentalRow(
            item=item.id, label=item.label, unit=item.unit, note=item.note,
            values=[_cell(c) if c else None for c in table.rows[item.id][:limit]],
            yoy=qs.yoy(ends, _values(table, item.id))[:limit],
            common_size=qs.common_size(_values(table, item.id), base)[:limit]
            if item.unit == "USD" else [None] * min(limit, len(ends)),
        )
        for item in cmap.statement(statement)
        if any(table.rows[item.id][:limit])
    ]  # fmt: skip
    return Envelope(
        data=FundamentalsTable(
            symbol=ticker, issuer_id=issuer_id, statement=statement, period=period,
            basis=basis, as_of=cutoff,
            periods=[FundamentalPeriod(end=p.end, start=p.start) for p in table.periods[:limit]],
            rows=rows,
            shares_outstanding=[SharesPoint(as_of=d, shares=v) for d, v in shares],
        ),
        meta=Meta(
            provider=provider, fetched_at=fetched_at,
            missing_capabilities=layer.router.missing(NEEDS),
        ),
    )  # fmt: skip


@router.get(
    "/fundamentals/{symbol}",
    response_model=Envelope[FundamentalsTable],
    operation_id="getFundamentals",
)
async def get_fundamentals(
    request: Request,
    symbol: str,
    statement: Statement = Statement.INCOME,
    period: View = View.ANNUAL,
    as_of: AsOf = None,
    limit: Annotated[int, Query(ge=1, le=40)] = 12,
    basis: BasisQuery = Basis.LATEST,
) -> Envelope[FundamentalsTable]:
    """One statement for a company as it was known on `as_of` (default: now), with YoY
    change and common-size ratios per cell."""
    return await _load(request, symbol, statement, period, as_of, limit, basis)


def _export_rows(table: FundamentalsTable) -> list[list[str | float | None]]:
    header: list[str | float | None] = ["Item", "Unit"]
    header += [p.end.isoformat() for p in table.periods]
    out = [header]
    for row in table.rows:
        out.append([row.label, row.unit, *(c.value if c else None for c in row.values)])
    return out


@router.get(
    "/fundamentals/{symbol}/export",
    operation_id="exportFundamentals",
    responses={200: {"content": {"text/csv": {}, XLSX: {}}}},
)
async def export_fundamentals(
    request: Request,
    symbol: str,
    statement: Statement = Statement.INCOME,
    period: View = View.ANNUAL,
    as_of: AsOf = None,
    limit: Annotated[int, Query(ge=1, le=40)] = 12,
    basis: BasisQuery = Basis.LATEST,
    format: ExportFormat = "csv",  # noqa: A002 - the query parameter's public name
) -> Response:
    """The same statement as a CSV or XLSX download (EQ-24)."""
    env = await _load(request, symbol, statement, period, as_of, limit, basis)
    table = env.data
    name = f"{table.symbol}-{statement.value}-{period.value}"
    rows = _export_rows(table)
    if format == "xlsx":
        sheet = f"{table.symbol} {statement.value} {period.value}"
        return Response(
            to_xlsx(sheet, rows), media_type=XLSX,
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
        )  # fmt: skip
    return Response(
        to_csv(rows), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )  # fmt: skip
