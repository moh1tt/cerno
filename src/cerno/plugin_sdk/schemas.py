# SPDX-License-Identifier: Apache-2.0
"""Normalized request/response models for every capability (03-architecture §5.1).

Plugins return these models only — never vendor-shaped dicts. All timestamps are
timezone-aware UTC; dates are exchange-local calendar dates. Fields a provider
can't supply stay `None`.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- Requests -------------------------------------------------------------------------


class SymbolRequest(Model):
    symbol: str = Field(min_length=1, max_length=20)


class SearchRequest(Model):
    query: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=20, ge=1, le=100)


class IdentifiersRequest(Model):
    symbols: list[str] = Field(min_length=1, max_length=100)


class CusipRequest(Model):
    cusips: list[str] = Field(min_length=1, max_length=100, description="9-character CUSIPs.")


class Form13FDatasetsRequest(Model):
    limit: int = Field(default=4, ge=1, le=60, description="Newest first.")


class Form13FHoldingsRequest(Model):
    dataset_id: str = Field(
        min_length=1, max_length=80, description="An id from `ownership.13f_datasets`."
    )


class UniverseRequest(Model):
    security_types: list[str] = Field(default_factory=list, description="Empty = all types.")


class QuotesRequest(Model):
    symbols: list[str] = Field(min_length=1, max_length=500)


class Adjustment(StrEnum):
    RAW = "raw"
    SPLIT = "split"
    TOTAL = "total"


class BarsRequest(Model):
    symbol: str
    start: date
    end: date
    adjust: Adjustment = Adjustment.SPLIT


class IntradayBarsRequest(Model):
    symbol: str
    start: AwareDatetime
    end: AwareDatetime
    interval_minutes: Literal[1, 5, 15, 30, 60] = 1


class PeriodType(StrEnum):
    ANNUAL = "annual"
    QUARTERLY = "quarterly"
    TTM = "ttm"
    INSTANT = "instant"
    YTD = "ytd"
    """Year to date: 6 or 9 months from the fiscal year start (10-Q cash flows)."""


class FundamentalsRequest(Model):
    symbol: str
    period: PeriodType | None = None
    concepts: list[str] = Field(default_factory=list, description="Empty = all available.")


class DateRangeRequest(Model):
    start: date
    end: date
    symbols: list[str] = Field(default_factory=list, description="Empty = whole market.")


class SymbolRangeRequest(Model):
    symbol: str
    start: date | None = None
    end: date | None = None


class NewsRequest(Model):
    symbols: list[str] = Field(default_factory=list, description="Empty = general market news.")
    since: AwareDatetime | None = None
    limit: int = Field(default=50, ge=1, le=500)


class StreamRequest(Model):
    symbols: list[str] = Field(min_length=1)


class FilingsRequest(Model):
    symbol: str
    forms: list[str] = Field(default_factory=list, description='e.g. ["10-K", "8-K"]')
    since: date | None = None
    limit: int = Field(default=100, ge=1, le=1000)


class LatestFilingsRequest(Model):
    """Newest filings across all companies (`filings.latest`), newest first."""

    forms: list[str] = Field(min_length=1, description='Exact form types, e.g. ["10-Q", "10-Q/A"]')
    since: AwareDatetime | None = Field(
        default=None, description="Only filings accepted at or after this time."
    )
    limit: int = Field(default=500, ge=1, le=5000)


class FilingDocumentRequest(Model):
    url: str


class TranscriptRequest(Model):
    symbol: str
    fiscal_year: int
    fiscal_quarter: int = Field(ge=1, le=4)


class SocialRequest(Model):
    symbol: str
    since: AwareDatetime | None = None
    limit: int = Field(default=100, ge=1, le=1000)


class MacroRequest(Model):
    series_id: str
    start: date | None = None
    end: date | None = None


class OptionsRequest(Model):
    underlying: str
    as_of: date | None = None
    expiration: date | None = None
    option_type: Literal["call", "put", "both"] = "both"
    min_oi: int = 0


class ChatMessage(Model):
    role: Literal["system", "user", "assistant", "tool"]
    content: str


class ChatRequest(Model):
    messages: list[ChatMessage] = Field(min_length=1)
    model: str | None = None
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1)
    json_schema: dict[str, Any] | None = None


class EmbedRequest(Model):
    texts: list[str] = Field(min_length=1)
    model: str | None = None


# --- Responses ------------------------------------------------------------------------


class SecurityRef(Model):
    symbol: str
    name: str
    exchange: str | None = None
    security_type: str | None = Field(default=None, description='"common", "etf", "adr", …')
    cik: str | None = None
    figi: str | None = None
    active: bool = True


class SecurityIdentifiers(Model):
    """Identifiers and type of one listed security (`reference.identifiers`)."""

    symbol: str = Field(description="As requested.")
    figi: str | None = Field(default=None, description="Composite (country-level) FIGI.")
    share_class_figi: str | None = None
    security_type: str | None = Field(
        default=None,
        description='"common", "adr", "etf", "fund", "preferred", "partnership", "unit", …',
    )
    name: str | None = None


class CusipMatch(Model):
    """The US listing a CUSIP belongs to (`reference.cusip`)."""

    cusip: str = Field(description="As requested.")
    symbol: str | None = Field(default=None, description="Cerno form (BRK-B).")
    figi: str | None = Field(default=None, description="Composite (country-level) FIGI.")
    share_class_figi: str | None = None
    security_type: str | None = None
    name: str | None = None


class Profile(Model):
    symbol: str
    name: str
    cik: str | None = None
    exchange: str | None = None
    country: str | None = None
    currency: str | None = None
    sic: str | None = None
    sector: str | None = None
    industry: str | None = None
    description: str | None = None
    website: str | None = None
    employees: int | None = None
    ipo_date: date | None = None


class Quote(Model):
    symbol: str
    ts: AwareDatetime
    last: float
    bid: float | None = None
    ask: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    prev_close: float | None = None
    volume: float | None = None
    venue: str | None = Field(default=None, description='e.g. "IEX" for single-venue feeds.')


class Bar(Model):
    ts: datetime = Field(
        description="Session date at 00:00 UTC for daily bars; bar open time for intraday."
    )
    open: float
    high: float
    low: float
    close: float
    volume: float
    adj_close: float | None = None


class FundamentalFact(Model):
    concept: str = Field(description='Standardized concept or XBRL tag, e.g. "us-gaap:Revenues".')
    value: float
    unit: str
    period_type: PeriodType
    period_start: date | None = None
    period_end: date
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    filed_at: AwareDatetime = Field(description="When the value became public (point-in-time).")
    form: str | None = None
    accession: str | None = None


class SharesOutstanding(Model):
    as_of: date
    shares: float
    filed_at: AwareDatetime | None = None


class EstimateConsensus(Model):
    fiscal_period_end: date
    period_type: PeriodType
    metric: Literal["eps", "revenue", "ebitda"]
    mean: float | None = None
    high: float | None = None
    low: float | None = None
    analysts: int | None = None
    as_of: date


class EarningsSurprise(Model):
    fiscal_period_end: date
    reported_at: AwareDatetime | None = None
    eps_actual: float | None = None
    eps_estimate: float | None = None
    revenue_actual: float | None = None
    revenue_estimate: float | None = None


class Split(Model):
    ex_date: date
    numerator: float
    denominator: float


class Dividend(Model):
    ex_date: date
    amount: float
    currency: str = "USD"
    pay_date: date | None = None
    record_date: date | None = None


class EarningsEvent(Model):
    symbol: str
    report_date: date
    time: Literal["bmo", "amc", "dmh", "unknown"] = "unknown"
    fiscal_period_end: date | None = None
    eps_estimate: float | None = None
    estimated: bool = Field(default=False, description="True when the date is inferred.")


class InsiderTransaction(Model):
    insider_name: str
    title: str | None = None
    transaction_date: date
    code: str = Field(description="SEC Form 4 transaction code, e.g. P (buy), S (sale).")
    shares: float
    price: float | None = None
    shares_after: float | None = None
    filed_at: AwareDatetime | None = None
    accession: str | None = None


class InstitutionalHolding(Model):
    holder_name: str
    holder_cik: str | None = None
    report_date: date
    shares: float
    value_usd: float | None = None
    filed_at: AwareDatetime | None = None


class Form13FDataset(Model):
    """One quarterly bulk file of Form 13F filings (`ownership.13f_datasets`)."""

    id: str = Field(description="Stable id, e.g. 01jun2026-31aug2026.")
    label: str
    filed_from: date = Field(description="First filing date the file covers.")
    filed_to: date = Field(description="Last filing date the file covers.")
    size_bytes: int | None = None


class Form13FFiling(Model):
    """One 13F holdings report: the cover of a batch of `Form13FHolding`s."""

    accession: str
    filer_cik: str
    filer_name: str
    form: str = Field(description='"13F-HR" or "13F-HR/A".')
    period: date = Field(description="Quarter end the holdings are reported for.")
    filed_at: AwareDatetime
    amendment_type: Literal["restatement", "new_holdings"] | None = Field(
        default=None, description="None for an original report."
    )


class Form13FHolding(Model):
    """One position of a 13F report: shares (not principal amounts), no options."""

    accession: str
    cusip: str
    figi: str | None = None
    issuer_name: str
    title_of_class: str | None = None
    shares: float
    value_usd: float


class Form13FBatch(Model):
    """A chunk of one dataset (`ownership.13f_holdings` streams these)."""

    filings: list[Form13FFiling] = Field(default_factory=list)
    holdings: list[Form13FHolding] = Field(default_factory=list)


class NewsItem(Model):
    id: str = Field(description="Provider-stable id (or URL hash).")
    title: str
    url: str
    published_at: AwareDatetime
    source: str | None = None
    summary: str | None = None
    symbols: list[str] = Field(default_factory=list)
    provider_sentiment: float | None = Field(default=None, ge=-1, le=1)


class Filing(Model):
    accession: str
    form: str
    filed_at: AwareDatetime
    period_of_report: date | None = None
    url: str
    description: str | None = None


class LatestFiling(Filing):
    """A filing from the market-wide feed; `filed_at` is the acceptance time."""

    cik: str = Field(description="Filer's SEC CIK, without leading zeros.")
    company: str


class FilingDocument(Model):
    url: str
    content_type: str
    text: str


class Transcript(Model):
    symbol: str
    fiscal_year: int
    fiscal_quarter: int
    held_at: AwareDatetime | None = None
    text: str


class SocialPost(Model):
    id: str
    platform: str
    created_at: AwareDatetime
    text: str
    url: str | None = None
    score: float | None = None
    label: Literal["bullish", "bearish"] | None = None


class MacroObservation(Model):
    date: date
    value: float | None


class ChatResponse(Model):
    content: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class EmbedResponse(Model):
    vectors: list[list[float]]
    model: str


class OptionContract(Model):
    """One row of an options chain (OP-1)."""

    symbol: str = Field(description="OCC option symbol, e.g. O:AAPL251219C00200000.")
    underlying: str
    expiration: date
    strike: float
    option_type: Literal["call", "put"]
    last: float | None = None
    bid: float | None = None
    ask: float | None = None
    mid: float | None = None
    volume: int | None = None
    open_interest: int | None = None
    iv: float | None = Field(default=None, description="Implied volatility (annualised, 0-inf).")
    delta: float | None = None
    gamma: float | None = None
    theta: float | None = Field(default=None, description="Theta per calendar day.")
    vega: float | None = Field(default=None, description="Vega per 1 vol point (1%).")
    rho: float | None = None
    itm: bool | None = None
    fetched_at: AwareDatetime
    provider: str


class ImpliedMove(Model):
    """ATM straddle implied-move estimate (OP-5)."""

    underlying: str
    expiry: date
    event_date: date | None = None
    straddle_mid: float
    spot: float
    implied_move_pct: float = Field(description="straddle_mid / spot.")
    one_sigma_low: float
    one_sigma_high: float
    fetched_at: AwareDatetime
    provider: str
