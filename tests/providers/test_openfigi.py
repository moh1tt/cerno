# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenFIGI plugin: contract kit on synthetic fixtures, plus type mapping and batching.

Fixtures: `uv run python tests/fixtures/synthetic/openfigi.py`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

import httpx
import pytest

from cerno.plugin_sdk import Capability, ProviderContext, ProviderError, RateLimitedError
from cerno.plugin_sdk.schemas import CusipRequest, IdentifiersRequest
from cerno.plugin_sdk.testing import FixedClock, ProviderContract
from cerno.providers.builtin.openfigi import OpenFigiConfig, OpenFigiProvider
from cerno.providers.builtin.openfigi.provider import parse_mapping, security_type, to_openfigi

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes"
NOW = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)


class TestOpenFigiContract(ProviderContract):
    provider_cls = OpenFigiProvider
    config = OpenFigiConfig()
    cassette_dir = CASSETTES / "openfigi"
    clock = FixedClock(NOW)
    samples: ClassVar = {
        Capability.REFERENCE_IDENTIFIERS: IdentifiersRequest(
            symbols=["AAPL", "TSM", "SPY", "BRK-B", "ZZZZQ"]
        ),
        Capability.REFERENCE_CUSIP: CusipRequest(cusips=["S00000AA1", "S00000BB2", "S00000ZZ9"]),
    }


@pytest.mark.parametrize(
    ("type1", "type2", "expected"),
    [
        ("Common Stock", "Common Stock", "common"),
        ("ADR", "Depositary Receipt", "adr"),
        ("NY Reg Shrs", "Depositary Receipt", "adr"),  # e.g. ASML
        ("ETP", "Mutual Fund", "etf"),
        ("REIT", "REIT", "common"),
        ("MLP", "Partnership Shares", "partnership"),
        ("Closed-End Fund", "Mutual Fund", "fund"),
        ("Something New", "Also New", None),
    ],
)
def test_security_types(type1: str, type2: str, expected: str | None) -> None:
    assert security_type({"securityType": type1, "securityType2": type2}) == expected


def test_parse_mapping_keeps_request_symbols_and_skips_misses() -> None:
    body = [
        {"data": [{"compositeFIGI": "BBG1", "securityType2": "Common Stock",
                   "marketSector": "Equity"}]},
        {"warning": "No identifier found."},
        {"error": "Invalid idValue"},
        {"data": [{"figi": "BBG2", "marketSector": "Equity", "securityType": "ETP"}]},
    ]  # fmt: skip
    found = parse_mapping(["BRK-B", "NOPE", "BAD", "XLK"], body)
    assert [(f.symbol, f.figi, f.security_type) for f in found] == [
        ("BRK-B", "BBG1", "common"),
        ("XLK", "BBG2", "etf"),
    ]
    with pytest.raises(ProviderError):
        parse_mapping(["A"], {"error": "bad"})
    assert to_openfigi(" brk-b ") == "BRK/B" and to_openfigi("BF.B") == "BF/B"


async def test_batches_of_ten_and_rate_limit() -> None:
    bodies: list[list[dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        jobs = json.loads(request.content)
        bodies.append(jobs)
        return httpx.Response(200, json=[{"warning": "No identifier found."}] * len(jobs))

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenFigiProvider(OpenFigiConfig(), ProviderContext(http=http))
    symbols = [f"T{i}" for i in range(23)]
    assert await provider.reference_identifiers(IdentifiersRequest(symbols=symbols)) == []
    assert [len(b) for b in bodies] == [10, 10, 3]
    assert bodies[0][0] == {"idType": "TICKER", "idValue": "T0", "exchCode": "US"}

    limited = OpenFigiProvider(
        OpenFigiConfig(),
        ProviderContext(http=httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _r: httpx.Response(429, headers={"retry-after": "30"})
        ))),
    )  # fmt: skip
    with pytest.raises(RateLimitedError):
        await limited.reference_identifiers(IdentifiersRequest(symbols=["AAPL"]))
