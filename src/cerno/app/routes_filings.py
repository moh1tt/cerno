# SPDX-License-Identifier: AGPL-3.0-or-later
"""Filings tab (P1-07c; EQ-80, EQ-81, EQ-82): the filing list, the inline reader and the
risk-factor diff. Documents are fetched by accession from the filing list, never by a
browser-supplied URL."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.filings import forms
from cerno.filings.diff import RiskDiff, Status, risk_diff
from cerno.filings.sections import Section, risk_factors, split
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.errors import NotFoundError
from cerno.plugin_sdk.schemas import Filing, FilingDocument, FilingDocumentRequest, FilingsRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.securities.resolve import resolve

router = APIRouter(prefix="/api/v1", tags=["filings"])

LIST_LIMIT = 1000
NEEDS = [Capability.FILINGS_LIST, Capability.FILINGS_DOCUMENT]


class FilingOut(BaseModel):
    accession: str
    form: str
    group: forms.FormGroup = Field(description="Type-filter group (EQ-80).")
    filed_at: datetime = Field(description="Accepted by the SEC.")
    period_of_report: date | None
    url: str = Field(description="The primary document on sec.gov.")
    description: str | None


class FilingsOut(BaseModel):
    symbol: str
    filings: list[FilingOut] = Field(description="Newest first.")


class SectionOut(BaseModel):
    id: str = Field(description='"1A", "II-1A", "2.02"; "cover" or "document".')
    label: str
    text: str


class DocumentOut(BaseModel):
    filing: FilingOut
    sections: list[SectionOut]
    risk_section: str | None = Field(description="Id of the Risk Factors section, if found.")
    diff_against: FilingOut | None = Field(
        description="The prior 10-K the risk-factor diff compares with (10-K only)."
    )


class DiffSentenceOut(BaseModel):
    text: str
    status: Status
    prior: str | None = Field(default=None, description="Prior wording of an edited sentence.")


class RiskDiffOut(BaseModel):
    filing: FilingOut
    prior: FilingOut
    paragraphs: list[list[DiffSentenceOut]]
    removed: list[str] = Field(description="Sentences only in the prior report.")
    added: int
    edited: int
    removed_count: int
    unchanged: int


def _out(f: Filing) -> FilingOut:
    return FilingOut(
        accession=f.accession,
        form=f.form,
        group=forms.group(f.form),
        filed_at=f.filed_at,
        period_of_report=f.period_of_report,
        url=f.url,
        description=f.description,
    )


def _cutoff(as_of: date | None) -> datetime:
    now = datetime.now(UTC)
    if as_of is None:
        return now
    return min(now, datetime.combine(as_of, time(23, 59, 59), NEW_YORK).astimezone(UTC))


async def _list(request: Request, symbol: str) -> tuple[str, list[Filing], Meta]:
    layer: ProviderLayer = request.app.state.providers
    found = await resolve(layer, request.app.state.storage.duck, symbol, datetime.now(UTC))
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    missing = layer.router.missing(NEEDS)
    try:
        routed = await layer.router.call(
            Capability.FILINGS_LIST, FilingsRequest(symbol=found.ticker, limit=LIST_LIMIT)
        )
    except MissingCapabilityError:
        return found.ticker, [], Meta(missing_capabilities=missing)
    except NotFoundError:
        return found.ticker, [], Meta(missing_capabilities=missing)
    except AllProvidersFailedError as exc:
        raise HTTPException(503, "No filings provider is answering right now") from exc
    return found.ticker, list(routed.data), Meta(**routed.meta(), missing_capabilities=missing)


async def _filing(request: Request, symbol: str, accession: str) -> tuple[Filing, list[Filing]]:
    _, filings, _ = await _list(request, symbol)
    hit = next((f for f in filings if f.accession == accession), None)
    if hit is None:
        raise HTTPException(404, f"No filing {accession} for {symbol.upper()}")
    return hit, filings


async def _document(layer: ProviderLayer, filing: Filing) -> FilingDocument | None:
    try:
        routed = await layer.router.call(
            Capability.FILINGS_DOCUMENT, FilingDocumentRequest(url=filing.url)
        )
    except MissingCapabilityError:
        return None
    except NotFoundError as exc:
        raise HTTPException(404, "The filing's document was not found") from exc
    except AllProvidersFailedError as exc:
        raise HTTPException(503, "No filings provider is answering right now") from exc
    doc: FilingDocument = routed.data
    return doc


@router.get("/filings/{symbol}", response_model=Envelope[FilingsOut], operation_id="getFilings")
async def get_filings(
    request: Request,
    symbol: str,
    as_of: Annotated[
        date | None, Query(description="Only filings accepted by the end of this day (ET).")
    ] = None,
) -> Envelope[FilingsOut]:
    """SEC filings, newest first, with their type-filter group (EQ-80)."""
    ticker, filings, meta = await _list(request, symbol)
    shown = forms.known(filings, _cutoff(as_of))
    return Envelope(data=FilingsOut(symbol=ticker, filings=[_out(f) for f in shown]), meta=meta)


@router.get(
    "/filings/{symbol}/{accession}",
    response_model=Envelope[DocumentOut | None],
    operation_id="getFilingDocument",
)
async def get_filing_document(
    request: Request, symbol: str, accession: str
) -> Envelope[DocumentOut | None]:
    """One filing's text split into its Items for the reader (EQ-81). `data` is null when no
    configured provider serves documents (`meta.missing_capabilities`)."""
    layer: ProviderLayer = request.app.state.providers
    filing, filings = await _filing(request, symbol, accession)
    missing = layer.router.missing(NEEDS)
    doc = await _document(layer, filing)
    if doc is None:
        return Envelope(data=None, meta=Meta(missing_capabilities=missing))
    sections: list[Section] = await asyncio.to_thread(split, doc.text, filing.form)
    risk = risk_factors(sections, filing.form)
    prior = forms.prior_annual(filings, filing) if filing.form in forms.ANNUAL_REPORTS else None
    return Envelope(
        data=DocumentOut(
            filing=_out(filing),
            sections=[SectionOut(id=s.id, label=s.label, text=s.text) for s in sections],
            risk_section=risk.id if risk else None,
            diff_against=_out(prior) if prior and risk else None,
        ),
        meta=Meta(missing_capabilities=missing),
    )


@router.get(
    "/filings/{symbol}/{accession}/risk-diff",
    response_model=Envelope[RiskDiffOut],
    operation_id="getRiskFactorDiff",
)
async def get_risk_diff(request: Request, symbol: str, accession: str) -> Envelope[RiskDiffOut]:
    """Item 1A changes against the prior 10-K, sentence by sentence (EQ-82)."""
    layer: ProviderLayer = request.app.state.providers
    filing, filings = await _filing(request, symbol, accession)
    if filing.form not in forms.ANNUAL_REPORTS:
        raise HTTPException(404, "The risk-factor diff compares 10-K annual reports")
    prior = forms.prior_annual(filings, filing)
    if prior is None:
        raise HTTPException(404, "No earlier 10-K to compare with")
    current_doc, prior_doc = await asyncio.gather(_document(layer, filing), _document(layer, prior))
    if current_doc is None or prior_doc is None:
        raise HTTPException(404, "Documents need a filings.document provider (SEC EDGAR)")

    def compute() -> RiskDiff | None:
        now = risk_factors(split(current_doc.text, filing.form), filing.form)
        then = risk_factors(split(prior_doc.text, prior.form), prior.form)
        return risk_diff(now.text, then.text) if now and then else None

    diff = await asyncio.to_thread(compute)
    if diff is None:
        raise HTTPException(404, "Item 1A (Risk Factors) was not found in both reports")
    return Envelope(
        data=RiskDiffOut(
            filing=_out(filing),
            prior=_out(prior),
            paragraphs=[
                [DiffSentenceOut(text=s.text, status=s.status, prior=s.prior) for s in p]
                for p in diff.paragraphs
            ],
            removed=diff.removed,
            added=diff.added,
            edited=diff.edited,
            removed_count=len(diff.removed),
            unchanged=diff.unchanged,
        ),
        meta=Meta(missing_capabilities=layer.router.missing(NEEDS)),
    )
