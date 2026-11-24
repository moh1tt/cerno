# SPDX-License-Identifier: AGPL-3.0-or-later
"""Contract kit for the SEC EDGAR plugin, replayed from recorded cassettes.

Re-record (needs network): `CERNO_RECORD=1 uv run pytest tests/providers/test_sec_edgar_contract.py`
then run `uv run python tests/fixtures/trim_sec_cassettes.py` to shrink SEC's
ticker list to the sample companies. Data is SEC public domain.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from cerno.plugin_sdk import Capability
from cerno.plugin_sdk.schemas import (
    FilingDocumentRequest,
    FilingsRequest,
    Form13FDatasetsRequest,
    Form13FHoldingsRequest,
    FundamentalsRequest,
    LatestFilingsRequest,
    SearchRequest,
    SymbolRequest,
    UniverseRequest,
)
from cerno.plugin_sdk.testing import ProviderContract
from cerno.providers.builtin.sec_edgar import SecEdgarConfig, SecEdgarProvider

CASSETTES = Path(__file__).parents[1] / "fixtures" / "cassettes" / "sec_edgar"
FORM4_URL = "https://www.sec.gov/Archives/edgar/data/320193/000114036126044952/form4.xml"


class TestSecEdgarContract(ProviderContract):
    provider_cls = SecEdgarProvider
    config = SecEdgarConfig(user_agent="cerno-tests fixtures@cerno.invalid")
    cassette_dir = CASSETTES
    # Order matters: the ticker list and submissions are fetched once per provider
    # instance, so they're recorded in the first cassette that needs them.
    samples: ClassVar = {
        Capability.REFERENCE_SEARCH: SearchRequest(query="apple", limit=5),
        Capability.REFERENCE_UNIVERSE: UniverseRequest(),
        Capability.REFERENCE_PROFILE: SymbolRequest(symbol="AAPL"),
        Capability.FILINGS_LIST: FilingsRequest(symbol="AAPL", forms=["10-K"], limit=5),
        Capability.OWNERSHIP_INSIDERS: SymbolRequest(symbol="AAPL"),
        Capability.FUNDAMENTALS_FACTS_ASREPORTED: FundamentalsRequest(
            symbol="AAPL", concepts=["us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax"]
        ),
        Capability.FUNDAMENTALS_SHARES: SymbolRequest(symbol="AAPL"),
        Capability.FILINGS_DOCUMENT: FilingDocumentRequest(url=FORM4_URL),
        Capability.FILINGS_LATEST: LatestFilingsRequest(forms=["10-K", "10-K/A"], limit=20),
        # Synthetic (tests/fixtures/synthetic/sec_13f.py): the real files are ~100 MB.
        Capability.OWNERSHIP_13F_DATASETS: Form13FDatasetsRequest(limit=2),
        Capability.OWNERSHIP_13F_HOLDINGS: Form13FHoldingsRequest(dataset_id="01jun2026-31aug2026"),
    }
