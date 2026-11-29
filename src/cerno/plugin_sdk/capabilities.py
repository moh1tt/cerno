# SPDX-License-Identifier: Apache-2.0
"""Capability names and their method signatures.

A capability `"bars.daily"` is implemented by the provider method `bars_daily`,
taking the request model and returning the response type listed here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Any

from cerno.plugin_sdk import schemas as s


class Capability(StrEnum):
    REFERENCE_SEARCH = "reference.search"
    REFERENCE_PROFILE = "reference.profile"
    REFERENCE_UNIVERSE = "reference.universe"
    REFERENCE_IDENTIFIERS = "reference.identifiers"
    REFERENCE_CUSIP = "reference.cusip"
    QUOTES_SNAPSHOT = "quotes.snapshot"
    QUOTES_STREAM = "quotes.stream"
    BARS_DAILY = "bars.daily"
    BARS_INTRADAY = "bars.intraday"
    FUNDAMENTALS_STATEMENTS = "fundamentals.statements"
    FUNDAMENTALS_FACTS_ASREPORTED = "fundamentals.facts_asreported"
    FUNDAMENTALS_SHARES = "fundamentals.shares"
    ESTIMATES_CONSENSUS = "estimates.consensus"
    ESTIMATES_SURPRISES = "estimates.surprises"
    CORPORATE_SPLITS = "corporate.splits"
    CORPORATE_DIVIDENDS = "corporate.dividends"
    CALENDAR_EARNINGS = "calendar.earnings"
    OWNERSHIP_INSIDERS = "ownership.insiders"
    OWNERSHIP_INSTITUTIONS = "ownership.institutions"
    OWNERSHIP_13F_DATASETS = "ownership.13f_datasets"
    OWNERSHIP_13F_HOLDINGS = "ownership.13f_holdings"
    NEWS_HEADLINES = "news.headlines"
    NEWS_STREAM = "news.stream"
    FILINGS_LIST = "filings.list"
    FILINGS_LATEST = "filings.latest"
    FILINGS_DOCUMENT = "filings.document"
    TRANSCRIPTS_GET = "transcripts.get"
    SOCIAL_MENTIONS = "social.mentions"
    MACRO_SERIES = "macro.series"
    OPTIONS_EXPIRATIONS = "options.expirations"
    OPTIONS_CHAIN = "options.chain"
    OPTIONS_GREEKS = "options.greeks"
    LLM_CHAT = "llm.chat"
    LLM_EMBED = "llm.embed"

    @property
    def method_name(self) -> str:
        return self.value.replace(".", "_")

    @property
    def signature(self) -> CapabilitySignature:
        return SIGNATURES[self]


@dataclass(frozen=True, slots=True)
class CapabilitySignature:
    request: type[s.Model]
    response: Any  # a model type or list[...] of one
    streaming: bool = False


C = Capability
SIGNATURES: dict[Capability, CapabilitySignature] = {
    C.REFERENCE_SEARCH: CapabilitySignature(s.SearchRequest, list[s.SecurityRef]),
    C.REFERENCE_PROFILE: CapabilitySignature(s.SymbolRequest, s.Profile),
    C.REFERENCE_UNIVERSE: CapabilitySignature(s.UniverseRequest, list[s.SecurityRef]),
    C.REFERENCE_IDENTIFIERS: CapabilitySignature(s.IdentifiersRequest, list[s.SecurityIdentifiers]),
    C.REFERENCE_CUSIP: CapabilitySignature(s.CusipRequest, list[s.CusipMatch]),
    C.QUOTES_SNAPSHOT: CapabilitySignature(s.QuotesRequest, list[s.Quote]),
    C.QUOTES_STREAM: CapabilitySignature(s.StreamRequest, s.Quote, streaming=True),
    C.BARS_DAILY: CapabilitySignature(s.BarsRequest, list[s.Bar]),
    C.BARS_INTRADAY: CapabilitySignature(s.IntradayBarsRequest, list[s.Bar]),
    C.FUNDAMENTALS_STATEMENTS: CapabilitySignature(s.FundamentalsRequest, list[s.FundamentalFact]),
    C.FUNDAMENTALS_FACTS_ASREPORTED: CapabilitySignature(
        s.FundamentalsRequest, list[s.FundamentalFact]
    ),
    C.FUNDAMENTALS_SHARES: CapabilitySignature(s.SymbolRequest, list[s.SharesOutstanding]),
    C.ESTIMATES_CONSENSUS: CapabilitySignature(s.SymbolRequest, list[s.EstimateConsensus]),
    C.ESTIMATES_SURPRISES: CapabilitySignature(s.SymbolRequest, list[s.EarningsSurprise]),
    C.CORPORATE_SPLITS: CapabilitySignature(s.SymbolRangeRequest, list[s.Split]),
    C.CORPORATE_DIVIDENDS: CapabilitySignature(s.SymbolRangeRequest, list[s.Dividend]),
    C.CALENDAR_EARNINGS: CapabilitySignature(s.DateRangeRequest, list[s.EarningsEvent]),
    C.OWNERSHIP_INSIDERS: CapabilitySignature(s.SymbolRequest, list[s.InsiderTransaction]),
    C.OWNERSHIP_INSTITUTIONS: CapabilitySignature(s.SymbolRequest, list[s.InstitutionalHolding]),
    C.OWNERSHIP_13F_DATASETS: CapabilitySignature(s.Form13FDatasetsRequest, list[s.Form13FDataset]),
    C.OWNERSHIP_13F_HOLDINGS: CapabilitySignature(
        s.Form13FHoldingsRequest, s.Form13FBatch, streaming=True
    ),
    C.NEWS_HEADLINES: CapabilitySignature(s.NewsRequest, list[s.NewsItem]),
    C.NEWS_STREAM: CapabilitySignature(s.StreamRequest, s.NewsItem, streaming=True),
    C.FILINGS_LIST: CapabilitySignature(s.FilingsRequest, list[s.Filing]),
    C.FILINGS_LATEST: CapabilitySignature(s.LatestFilingsRequest, list[s.LatestFiling]),
    C.FILINGS_DOCUMENT: CapabilitySignature(s.FilingDocumentRequest, s.FilingDocument),
    C.TRANSCRIPTS_GET: CapabilitySignature(s.TranscriptRequest, s.Transcript),
    C.SOCIAL_MENTIONS: CapabilitySignature(s.SocialRequest, list[s.SocialPost]),
    C.MACRO_SERIES: CapabilitySignature(s.MacroRequest, list[s.MacroObservation]),
    C.OPTIONS_EXPIRATIONS: CapabilitySignature(s.OptionsRequest, list[date]),
    C.OPTIONS_CHAIN: CapabilitySignature(s.OptionsRequest, list[s.OptionContract]),
    C.OPTIONS_GREEKS: CapabilitySignature(s.OptionsRequest, list[s.OptionContract]),
    C.LLM_CHAT: CapabilitySignature(s.ChatRequest, s.ChatResponse),
    C.LLM_EMBED: CapabilitySignature(s.EmbedRequest, s.EmbedResponse),
}
