# SPDX-License-Identifier: AGPL-3.0-or-later
"""SEC EDGAR provider (MD-1, MD-52): free, keyless, public-domain US filings data.

SEC's fair-access policy requires a declared User-Agent with contact details
(`CERNO_SEC_USER_AGENT`, e.g. "Jane Doe jane@example.com") and at most 10 requests/s.
The plugin paces its own HTTP calls to that limit, since one capability call
(e.g. insiders) can need several requests.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode, urlsplit
from xml.etree.ElementTree import ParseError

import httpx
from pydantic import BaseModel, ConfigDict, Field

from cerno.plugin_sdk import (
    AuthError,
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    NotFoundError,
    Provider,
    ProviderContext,
    ProviderError,
    RateLimit,
    RateLimitedError,
    Window,
)
from cerno.plugin_sdk.schemas import (
    Filing,
    FilingDocument,
    FilingDocumentRequest,
    FilingsRequest,
    Form13FBatch,
    Form13FDataset,
    Form13FDatasetsRequest,
    Form13FHoldingsRequest,
    FundamentalFact,
    FundamentalsRequest,
    InsiderTransaction,
    LatestFiling,
    LatestFilingsRequest,
    Profile,
    SearchRequest,
    SecurityRef,
    SharesOutstanding,
    SymbolRequest,
    UniverseRequest,
)
from cerno.providers.builtin.sec_edgar import form13f, parse

TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
CURRENT_URL = "https://www.sec.gov/cgi-bin/browse-edgar"
FEED_PAGE = 100  # SEC's maximum page size
FEED_MAX_PAGES = 20
"""Per form type. The feed covers the last few business days; peak earnings days have a
few thousand 10-Qs."""
DATA = "https://data.sec.gov"
SEC_HOSTS = frozenset({"www.sec.gov", "sec.gov", "data.sec.gov"})
HEALTH_CIK = 320193  # Apple: a small, always-present concept document
MAX_CONCEPT_CALLS = 5
"""Up to this many concepts are fetched one by one; more → the full company-facts file."""
INSIDER_FILINGS = 8
MAX_DOCUMENT_BYTES = 64_000_000  # large inline-XBRL 10-Ks (e.g. banks) exceed 30 MB
REFERENCE_TTL = timedelta(hours=12)
SUBMISSIONS_TTL = timedelta(minutes=10)
SUBMISSIONS_CACHED = 32
"""Submissions documents kept in memory (each is up to a few MB parsed): enough for one
company's filings/insiders/profile burst; bulk jobs (classification) stream through."""


class SecEdgarConfig(BaseModel):
    model_config = ConfigDict(validate_by_name=True, validate_by_alias=True)

    user_agent: str = Field(
        validation_alias="CERNO_SEC_USER_AGENT",
        min_length=5,
        pattern=r"@",
        description='Contact User-Agent required by SEC, e.g. "Jane Doe jane@example.com".',
    )


class _Pacer:
    """Spaces requests at least `interval` seconds apart."""

    def __init__(self, per_second: int) -> None:
        self._interval = 1.0 / per_second
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._next > now:
                await asyncio.sleep(self._next - now)
            self._next = max(now, self._next) + self._interval


class SecEdgarProvider(Provider):
    id = "sec_edgar"
    display_name = "SEC EDGAR"
    homepage = "https://www.sec.gov/edgar/search/"
    terms_url = "https://www.sec.gov/os/accessing-edgar-data"
    requires_key = False
    config_schema = SecEdgarConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(10, Window.SECOND),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.REFERENCE_SEARCH: CapabilitySpec(latency=Latency.STATIC, quality=60),
        Capability.REFERENCE_PROFILE: CapabilitySpec(
            latency=Latency.STATIC, quality=60, notes="Name, SIC industry, exchange, website"
        ),
        Capability.REFERENCE_UNIVERSE: CapabilitySpec(latency=Latency.STATIC, quality=70),
        Capability.FUNDAMENTALS_FACTS_ASREPORTED: CapabilitySpec(
            latency=Latency.STATIC, quality=90, notes="XBRL facts as filed, point-in-time"
        ),
        Capability.FUNDAMENTALS_SHARES: CapabilitySpec(latency=Latency.STATIC, quality=85),
        Capability.FILINGS_LIST: CapabilitySpec(
            latency=Latency.STATIC, quality=95, notes="Most recent ~1,000 filings per company"
        ),
        Capability.FILINGS_LATEST: CapabilitySpec(
            latency=Latency.DELAYED,
            quality=95,
            notes="Latest filings feed: the last few business days, all companies",
        ),
        Capability.FILINGS_DOCUMENT: CapabilitySpec(latency=Latency.STATIC, quality=95),
        Capability.OWNERSHIP_INSIDERS: CapabilitySpec(
            latency=Latency.STATIC,
            quality=90,
            cost=1 + INSIDER_FILINGS,
            notes=f"Form 4, latest {INSIDER_FILINGS} filings",
        ),
        Capability.OWNERSHIP_13F_DATASETS: CapabilitySpec(
            latency=Latency.STATIC, quality=95, notes="Quarterly Form 13F data sets"
        ),
        Capability.OWNERSHIP_13F_HOLDINGS: CapabilitySpec(
            latency=Latency.STATIC,
            quality=95,
            notes="Downloads one quarterly 13F file (~100 MB) and streams its share positions",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        assert isinstance(config, SecEdgarConfig)
        self._headers = {"User-Agent": config.user_agent, "Accept-Encoding": "gzip, deflate"}
        self._pacer = _Pacer(per_second=10)
        self._tickers: tuple[datetime, dict[str, parse.TickerRow]] | None = None
        self._submissions: OrderedDict[int, tuple[datetime, dict[str, Any]]] = OrderedDict()

    # --- HTTP ---------------------------------------------------------------------------

    async def _get(self, url: str) -> httpx.Response:
        await self._pacer.wait()
        r = await self.ctx.http.get(url, headers=self._headers)
        if r.status_code == 404:
            raise NotFoundError(f"SEC has no document at {urlsplit(url).path}")
        if r.status_code == 429 or (r.status_code == 403 and "rate" in r.text.lower()):
            raise RateLimitedError("SEC request rate threshold exceeded", retry_after=600)
        if r.status_code == 403:
            raise AuthError("SEC rejected the request; set CERNO_SEC_USER_AGENT to 'Name email'")
        if r.status_code >= 400:
            raise ProviderError(f"SEC returned HTTP {r.status_code}")
        return r

    async def _json(self, url: str) -> Any:
        return (await self._get(url)).json()

    def _fresh(self, fetched_at: datetime, ttl: timedelta) -> bool:
        return self.ctx.clock.now() - fetched_at < ttl

    async def _ticker_map(self) -> dict[str, parse.TickerRow]:
        if self._tickers is None or not self._fresh(self._tickers[0], REFERENCE_TTL):
            rows = parse.parse_tickers(await self._json(TICKERS_URL))
            self._tickers = (self.ctx.clock.now(), rows)
        return self._tickers[1]

    async def _lookup(self, symbol: str) -> parse.TickerRow:
        row = (await self._ticker_map()).get(parse.normalize_symbol(symbol))
        if row is None:
            raise NotFoundError(f"{symbol} is not in SEC's ticker list")
        return row

    async def _submissions_for(self, cik: int) -> dict[str, Any]:
        cached = self._submissions.get(cik)
        if cached is None or not self._fresh(cached[0], SUBMISSIONS_TTL):
            body = await self._json(f"{DATA}/submissions/CIK{parse.cik10(cik)}.json")
            cached = (self.ctx.clock.now(), body)
            self._submissions[cik] = cached
        self._submissions.move_to_end(cik)
        while len(self._submissions) > SUBMISSIONS_CACHED:
            self._submissions.popitem(last=False)
        return cached[1]

    # --- capabilities -------------------------------------------------------------------

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            await self._json(
                f"{DATA}/api/xbrl/companyconcept/CIK{parse.cik10(HEALTH_CIK)}"
                f"/dei/EntityCommonStockSharesOutstanding.json"
            )
        except (ProviderError, httpx.HTTPError) as exc:
            return Health(ok=False, message=str(exc) or type(exc).__name__)
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), plan="free")

    async def reference_search(self, req: SearchRequest) -> list[SecurityRef]:
        rows = await self._ticker_map()
        return parse.search_tickers(rows.values(), req.query, req.limit)

    async def reference_universe(self, req: UniverseRequest) -> list[SecurityRef]:
        # SEC's list doesn't type securities; it is operating companies (common/ADR), no ETFs.
        if req.security_types and not {"common", "adr"} & set(req.security_types):
            return []
        return [row.ref() for row in (await self._ticker_map()).values()]

    async def reference_profile(self, req: SymbolRequest) -> Profile:
        row = await self._lookup(req.symbol)
        return parse.parse_profile(row.symbol, await self._submissions_for(row.cik))

    async def fundamentals_facts_asreported(
        self, req: FundamentalsRequest
    ) -> list[FundamentalFact]:
        row = await self._lookup(req.symbol)
        cik = parse.cik10(row.cik)
        if req.concepts and len(req.concepts) <= MAX_CONCEPT_CALLS:
            facts: list[FundamentalFact] = []
            for concept in req.concepts:
                taxonomy, tag = parse.split_concept(concept)
                url = f"{DATA}/api/xbrl/companyconcept/CIK{cik}/{taxonomy}/{tag}.json"
                try:
                    body = await self._json(url)
                except NotFoundError:
                    continue  # the company never reported this concept
                facts.extend(
                    parse.concept_facts(f"{taxonomy}:{tag}", body.get("units") or {}, req.period)
                )
        else:
            body = await self._json(f"{DATA}/api/xbrl/companyfacts/CIK{cik}.json")
            facts = parse.company_facts(body, req.concepts, req.period)
        if not facts:
            raise NotFoundError(f"no XBRL facts for {req.symbol}")
        return facts

    async def fundamentals_shares(self, req: SymbolRequest) -> list[SharesOutstanding]:
        row = await self._lookup(req.symbol)
        taxonomy, tag = parse.split_concept(parse.SHARES_CONCEPT)
        body = await self._json(
            f"{DATA}/api/xbrl/companyconcept/CIK{parse.cik10(row.cik)}/{taxonomy}/{tag}.json"
        )
        return parse.shares_outstanding(body)

    async def filings_list(self, req: FilingsRequest) -> list[Filing]:
        row = await self._lookup(req.symbol)
        forms = set(req.forms)
        out: list[Filing] = []
        for f in parse.recent_filings(await self._submissions_for(row.cik)):
            if forms and f.form not in forms:
                continue
            if req.since and f.filing_date < req.since:
                break  # newest first
            out.append(parse.to_filing(row.cik, f))
            if len(out) >= req.limit:
                break
        return out

    async def filings_latest(self, req: LatestFilingsRequest) -> list[LatestFiling]:
        wanted = set(req.forms)
        # SEC's `type` filter matches by prefix: "10-K" also returns 10-K/A and 10-KT.
        queries = sorted(f for f in wanted if not any(g != f and f.startswith(g) for g in wanted))
        found: dict[tuple[str, str], LatestFiling] = {}
        for form in queries:
            for page in range(FEED_MAX_PAGES):
                query = urlencode({
                    "action": "getcurrent", "type": form, "company": "", "dateb": "",
                    "owner": "include", "start": page * FEED_PAGE, "count": FEED_PAGE,
                    "output": "atom",
                })  # fmt: skip
                body = (await self._get(f"{CURRENT_URL}?{query}")).content
                try:
                    entries = parse.current_feed(body)
                except ParseError as exc:
                    raise ProviderError("SEC's latest-filings feed was not valid XML") from exc
                for e in entries:
                    if e.form in wanted and (req.since is None or e.filed_at >= req.since):
                        found.setdefault((e.accession, e.cik), e)
                older = req.since is not None and bool(entries) and entries[-1].filed_at < req.since
                if len(entries) < FEED_PAGE or older or len(found) >= req.limit:
                    break
        newest = sorted(found.values(), key=lambda f: (f.filed_at, f.accession), reverse=True)
        return newest[: req.limit]

    async def filings_document(self, req: FilingDocumentRequest) -> FilingDocument:
        parts = urlsplit(req.url)
        if parts.scheme != "https" or parts.hostname not in SEC_HOSTS:
            raise NotFoundError("not an SEC EDGAR URL")
        r = await self._get(req.url)
        if len(r.content) > MAX_DOCUMENT_BYTES:
            raise ProviderError("document is larger than 64 MB")
        content_type = r.headers.get("content-type", "text/plain").split(";")[0].strip()
        text = parse.html_to_text(r.text) if "html" in content_type else r.text
        return FilingDocument(url=req.url, content_type=content_type, text=text)

    async def ownership_insiders(self, req: SymbolRequest) -> list[InsiderTransaction]:
        row = await self._lookup(req.symbol)
        recent = parse.recent_filings(await self._submissions_for(row.cik))
        form4s = [f for f in recent if f.form in {"4", "4/A"}][:INSIDER_FILINGS]
        out: list[InsiderTransaction] = []
        for f in form4s:
            xml = (await self._get(parse.raw_ownership_xml_url(row.cik, f))).text
            out.extend(parse.parse_form4(xml, f.filed_at, f.accession))
        return out

    async def _datasets(self) -> list[form13f.Listed]:
        return form13f.parse_listing((await self._get(form13f.LISTING_URL)).text)

    async def ownership_13f_datasets(self, req: Form13FDatasetsRequest) -> list[Form13FDataset]:
        return [x.dataset for x in (await self._datasets())[: req.limit]]

    async def _download(self, url: str, dest: Path) -> None:
        await self._pacer.wait()
        async with self.ctx.http.stream("GET", url, headers=self._headers) as r:
            if r.status_code == 404:
                raise NotFoundError("SEC has no such 13F data set")
            if r.status_code == 403:
                raise AuthError("SEC rejected the request; set CERNO_SEC_USER_AGENT")
            if r.status_code >= 400:
                raise ProviderError(f"SEC returned HTTP {r.status_code}")
            size = 0
            with dest.open("wb") as f:
                async for chunk in r.aiter_bytes():
                    size += len(chunk)
                    if size > form13f.MAX_ZIP_BYTES:
                        raise ProviderError("SEC's 13F file is larger than expected")
                    await asyncio.to_thread(f.write, chunk)

    async def ownership_13f_holdings(
        self, req: Form13FHoldingsRequest
    ) -> AsyncIterator[Form13FBatch]:
        """Download one data set to a temporary file, then stream its reports and share
        positions; parsing runs in a worker thread and the file is removed afterwards."""
        listed = {x.dataset.id: x for x in await self._datasets()}.get(req.dataset_id.lower())
        if listed is None:
            raise NotFoundError(f"SEC lists no 13F data set {req.dataset_id}")
        fd, name = tempfile.mkstemp(prefix="cerno-13f-", suffix=".zip")
        os.close(fd)
        path = Path(name)
        reader = form13f.batches(path)
        try:
            await self._download(f"https://www.sec.gov{listed.path}", path)
            done = object()
            while (batch := await asyncio.to_thread(next, reader, done)) is not done:
                assert isinstance(batch, Form13FBatch)
                yield batch
        finally:
            reader.close()  # closes the ZIP so the file can be removed (Windows)
            await asyncio.to_thread(path.unlink, missing_ok=True)
