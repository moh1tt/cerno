# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenFIGI provider (MD-10, MD-14): free, keyless FIGIs and security types.

One `POST /v3/mapping` call maps up to 10 US tickers (the keyless batch size) to their
composite FIGI, share-class FIGI and Bloomberg security type, which tells ADRs and other
depositary receipts (`securityType2 = "Depositary Receipt"`), ETFs (`ETP`) and common
stock apart. Tickers OpenFIGI doesn't know are left out of the answer.

Share classes are written with a slash at OpenFIGI (`BRK/B`); Cerno uses a dash (`BRK-B`).

`reference.cusip` maps CUSIPs (how 13F reports name securities, EQ-70) to their US
listing the same way, with `idType = ID_CUSIP`.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

from pydantic import BaseModel

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Latency,
    Provider,
    ProviderContext,
    ProviderError,
    RateLimit,
    Window,
)
from cerno.plugin_sdk.schemas import (
    CusipMatch,
    CusipRequest,
    IdentifiersRequest,
    SecurityIdentifiers,
)
from cerno.providers.builtin._rest import RestClient

API = "https://api.openfigi.com/v3"
BATCH = 10
"""Jobs per mapping request without an API key."""

_TYPES2 = {
    "Depositary Receipt": "adr",
    "Common Stock": "common",
    "REIT": "common",
    "Preference": "preferred",
    "Partnership Shares": "partnership",
    "Unit": "unit",
    "Right": "right",
    "Warrant": "warrant",
}
_TYPES = {"ETP": "etf", "Closed-End Fund": "fund", "Open-End Fund": "fund"}


class OpenFigiConfig(BaseModel):
    """No settings: OpenFIGI's mapping API works without a key."""


def to_openfigi(symbol: str) -> str:
    return symbol.strip().upper().replace("-", "/").replace(".", "/")


def security_type(row: Mapping[str, Any]) -> str | None:
    """Bloomberg's type fields → Cerno's security types (None when unknown)."""
    return _TYPES.get(str(row.get("securityType") or "")) or _TYPES2.get(
        str(row.get("securityType2") or "")
    )


def from_openfigi(ticker: str) -> str:
    return ticker.strip().upper().replace("/", "-").replace(" ", "-")


def _equity(result: Any) -> dict[str, Any] | None:
    rows = result.get("data") if isinstance(result, dict) else None
    equity = [r for r in rows or [] if r.get("marketSector") in (None, "Equity")]
    return equity[0] if equity else None


def parse_cusips(cusips: Iterable[str], body: Any) -> list[CusipMatch]:
    """One result per job, in request order; CUSIPs OpenFIGI doesn't know are left out."""
    if not isinstance(body, list):
        raise ProviderError("OpenFIGI returned an unexpected response")
    out = []
    for cusip, result in zip(cusips, body, strict=False):
        row = _equity(result)
        if row is None:
            continue
        ticker = row.get("ticker")
        out.append(
            CusipMatch(
                cusip=cusip,
                symbol=from_openfigi(ticker) if ticker else None,
                figi=row.get("compositeFIGI") or row.get("figi"),
                share_class_figi=row.get("shareClassFIGI"),
                security_type=security_type(row),
                name=row.get("name"),
            )
        )
    return out


def parse_mapping(symbols: Iterable[str], body: Any) -> list[SecurityIdentifiers]:
    """One result per job, in request order: `{"data": [...]}`, `{"warning"}` or `{"error"}`."""
    if not isinstance(body, list):
        raise ProviderError("OpenFIGI returned an unexpected response")
    out = []
    for symbol, result in zip(symbols, body, strict=False):
        rows = result.get("data") if isinstance(result, dict) else None
        equity = [r for r in rows or [] if r.get("marketSector") in (None, "Equity")]
        if not equity:
            continue
        row = equity[0]
        out.append(
            SecurityIdentifiers(
                symbol=symbol,
                figi=row.get("compositeFIGI") or row.get("figi"),
                share_class_figi=row.get("shareClassFIGI"),
                security_type=security_type(row),
                name=row.get("name"),
            )
        )
    return out


class OpenFigiProvider(Provider):
    id = "openfigi"
    display_name = "OpenFIGI"
    homepage = "https://www.openfigi.com"
    signup_url = "https://www.openfigi.com/api"
    terms_url = "https://www.openfigi.com/docs/terms-of-service"
    requires_key = False
    config_schema = OpenFigiConfig
    version = "0.1.0"
    author = "Cerno contributors"
    rate_limits = (RateLimit(25, Window.MINUTE),)
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.REFERENCE_IDENTIFIERS: CapabilitySpec(
            latency=Latency.STATIC,
            quality=90,
            notes="Composite FIGI and security type (ADR, ETF, common…), 10 tickers per call",
        ),
        Capability.REFERENCE_CUSIP: CapabilitySpec(
            latency=Latency.STATIC,
            quality=90,
            notes="CUSIP → US listing for 13F holdings, 10 CUSIPs per call",
        ),
    }

    def __init__(self, config: BaseModel, ctx: ProviderContext) -> None:
        super().__init__(config, ctx)
        self._api = RestClient(name="OpenFIGI", base_url=API, ctx=ctx, limits=self.rate_limits)

    async def _map(self, symbols: list[str]) -> list[SecurityIdentifiers]:
        jobs = [{"idType": "TICKER", "idValue": to_openfigi(s), "exchCode": "US"} for s in symbols]
        return parse_mapping(symbols, await self._api.post_json("mapping", jobs))

    async def healthcheck(self) -> Health:
        started = time.perf_counter()
        try:
            found = await self._map(["AAPL"])
        except ProviderError as exc:
            return Health(ok=False, message=str(exc))
        if not found or not found[0].figi:
            return Health(ok=False, message="Unexpected response from OpenFIGI")
        latency = (time.perf_counter() - started) * 1000
        return Health(ok=True, latency_ms=round(latency, 1), message="Reachable, no key needed")

    async def reference_identifiers(self, req: IdentifiersRequest) -> list[SecurityIdentifiers]:
        out: list[SecurityIdentifiers] = []
        for start in range(0, len(req.symbols), BATCH):
            out += await self._map(req.symbols[start : start + BATCH])
        return out

    async def reference_cusip(self, req: CusipRequest) -> list[CusipMatch]:
        out: list[CusipMatch] = []
        for start in range(0, len(req.cusips), BATCH):
            chunk = req.cusips[start : start + BATCH]
            jobs = [{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in chunk]
            out += parse_cusips(chunk, await self._api.post_json("mapping", jobs))
        return out
