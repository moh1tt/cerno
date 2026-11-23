# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unit tests for SEC EDGAR parsing rules and HTTP error mapping (hand-written payloads)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from cerno.plugin_sdk import AuthError, NotFoundError, ProviderContext, RateLimitedError
from cerno.plugin_sdk.schemas import (
    FilingDocumentRequest,
    FilingsRequest,
    FundamentalsRequest,
    PeriodType,
    SearchRequest,
    SymbolRequest,
)
from cerno.providers.builtin.sec_edgar import SecEdgarConfig, SecEdgarProvider, parse
from cerno.providers.builtin.sec_edgar.provider import TICKERS_URL
from cerno.providers.registry import ProviderState, load_config

UA = "cerno-tests fixtures@cerno.invalid"
TICKERS = {
    "fields": ["cik", "name", "ticker", "exchange"],
    "data": [
        [320193, "Apple Inc.", "AAPL", "Nasdaq"],
        [1418121, "Apple Hospitality REIT, Inc.", "APLE", "NYSE"],
        [1067983, "BERKSHIRE HATHAWAY INC", "BRK-B", "NYSE"],
        [1067983, "BERKSHIRE HATHAWAY INC", "BRK-A", None],
        [9999, "Pineapple Corp", "PNPL", "OTC"],
    ],
}


def test_normalize_symbol() -> None:
    assert parse.normalize_symbol(" brk.b ") == "BRK-B"
    assert parse.normalize_symbol("BF/A") == "BF-A"
    assert parse.cik10(320193) == "0000320193"


def test_search_ranks_symbol_then_name() -> None:
    rows = parse.parse_tickers(TICKERS)
    assert rows["BRK-A"].exchange is None
    hits = [r.symbol for r in parse.search_tickers(rows.values(), "apple", 10)]
    assert hits == ["AAPL", "APLE", "PNPL"]  # name prefix before substring
    assert parse.search_tickers(rows.values(), "brk.b", 10)[0].symbol == "BRK-B"
    assert parse.search_tickers(rows.values(), "AP", 1)[0].symbol == "APLE"


def test_classify_period() -> None:
    assert parse.classify_period(None, date(2024, 9, 28)) is PeriodType.INSTANT
    assert parse.classify_period(date(2024, 6, 30), date(2024, 9, 28)) is PeriodType.QUARTERLY
    assert parse.classify_period(date(2023, 10, 1), date(2024, 9, 28)) is PeriodType.ANNUAL
    assert parse.classify_period(date(2023, 10, 1), date(2024, 6, 29)) is PeriodType.YTD  # 9 mo
    assert parse.classify_period(date(2023, 10, 1), date(2024, 3, 30)) is PeriodType.YTD  # 6 mo
    assert parse.classify_period(date(2023, 10, 1), date(2024, 1, 31)) is None  # 4 months


def test_filed_date_is_public_at_end_of_new_york_day() -> None:
    # 23:59:59 EDT on 2024-11-01 == 03:59:59 UTC next day: never visible early (PIT).
    assert parse.end_of_day_et(date(2024, 11, 1)) == datetime(2024, 11, 2, 3, 59, 59, tzinfo=UTC)


def _entry(**kw: Any) -> dict[str, Any]:
    base = {"val": 100, "accn": "0000320193-24-000123", "fy": 2024, "fp": "FY", "form": "10-K"}
    return base | {"filed": "2024-11-01"} | kw


def test_concept_facts_keep_comparatives_and_ytd() -> None:
    units = {
        "USD": [
            _entry(start="2023-10-01", end="2024-09-28", val=391),
            _entry(start="2023-10-01", end="2024-09-28", val=391),  # duplicate frame
            _entry(start="2022-09-25", end="2023-09-30", val=383),  # prior-year comparative
            _entry(start="2023-10-01", end="2024-06-29", val=296),  # 9-month YTD
            _entry(start="2024-06-30", end="2024-09-28", val=95),
            _entry(start="2023-10-01", end="2024-02-15", val=1),  # odd span: dropped
        ]
    }
    facts = list(parse.concept_facts("us-gaap:Revenues", units, None))
    assert [(f.period_type, f.value) for f in facts] == [
        (PeriodType.ANNUAL, 391),
        (PeriodType.ANNUAL, 383),
        (PeriodType.YTD, 296),
        (PeriodType.QUARTERLY, 95),
    ]
    annual = list(parse.concept_facts("us-gaap:Revenues", units, PeriodType.ANNUAL))
    assert len(annual) == 2 and annual[0].filed_at.tzinfo is not None


def test_company_facts_filters_concepts() -> None:
    payload = {
        "facts": {
            "us-gaap": {
                "Revenues": {"units": {"USD": [_entry(start="2023-10-01", end="2024-09-28")]}},
                "Assets": {"units": {"USD": [_entry(end="2024-09-28")]}},
            },
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {"shares": [_entry(end="2024-10-18")]}
                }
            },
        }
    }
    assert len(parse.company_facts(payload, [], None)) == 3
    only = parse.company_facts(payload, ["us-gaap:Assets"], None)
    assert [(f.concept, f.period_type) for f in only] == [("us-gaap:Assets", PeriodType.INSTANT)]
    assert parse.split_concept("Revenues") == ("us-gaap", "Revenues")


def test_shares_sum_classes_per_filing() -> None:
    payload = {
        "units": {
            "shares": [
                _entry(end="2024-10-18", val=5_800, accn="A1"),  # class A
                _entry(end="2024-10-18", val=860, accn="A1"),  # class C
                _entry(end="2025-01-20", val=6_500, accn="A2", filed="2025-01-30"),
            ]
        }
    }
    rows = parse.shares_outstanding(payload)
    assert [(r.as_of, r.shares) for r in rows] == [
        (date(2024, 10, 18), 6_660),
        (date(2025, 1, 20), 6_500),
    ]


FORM4 = """<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2024-11-15</value></transactionDate>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>1000</value></transactionShares>
        <transactionPricePerShare><value>228.5</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>4000</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2024-11-15-05:00</value></transactionDate>
      <transactionCoding><transactionCode>M</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>500</value></transactionShares>
        <transactionPricePerShare><footnoteId id="F1"/></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""


def test_parse_form4_signs_and_titles() -> None:
    filed = datetime(2024, 11, 18, 21, 30, tzinfo=UTC)
    txs = parse.parse_form4(FORM4, filed, "0001-24-1")
    assert [(t.code, t.shares, t.price, t.shares_after) for t in txs] == [
        ("S", -1000, 228.5, 4000),
        ("M", 500, None, None),
    ]
    assert txs[0].insider_name == "Doe Jane" and txs[0].title == "Director"
    assert txs[1].transaction_date == date(2024, 11, 15)


def test_raw_form4_url_drops_xsl_folder() -> None:
    row = parse.FilingRow(
        "0001140361-26-044952", "4", date(2026, 11, 19), datetime.now(UTC), None,
        "xslF345X06/form4.xml", None,
    )  # fmt: skip
    assert parse.raw_ownership_xml_url(320193, row) == (
        "https://www.sec.gov/Archives/edgar/data/320193/000114036126044952/form4.xml"
    )


def test_html_to_text_skips_hidden_xbrl_header() -> None:
    html = (
        "<html><head><title>x</title><style>p{}</style></head><body>"
        "<div style='display:none'><ix:header>junk</ix:header></div>"
        "<p>Item&nbsp;1.  Business</p><table><tr><td>Revenue</td><td>391</td></tr></table>"
        "<script>alert(1)</script></body></html>"
    )
    assert parse.html_to_text(html) == "Item 1. Business\n\nRevenue 391"


def test_profile_country() -> None:
    business = {"isForeignLocation": 1, "stateOrCountryDescription": "Taiwan"}
    sub = {"cik": "1046179", "name": "TSMC", "sic": "3674", "sicDescription": "Semiconductors",
           "exchanges": ["NYSE"], "website": "", "description": "",
           "addresses": {"business": business}}  # fmt: skip
    p = parse.parse_profile("TSM", sub)
    assert (p.country, p.exchange, p.industry, p.website) == (
        "Taiwan",
        "NYSE",
        "Semiconductors",
        None,
    )


# --- provider over a mock transport ----------------------------------------------------


def _provider(handler: Any) -> SecEdgarProvider:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return SecEdgarProvider(SecEdgarConfig(user_agent=UA), ProviderContext(http=http))


def _routes(extra: dict[str, httpx.Response]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["User-Agent"] == UA
        url = str(request.url)
        if url == TICKERS_URL:
            return httpx.Response(200, json=TICKERS)
        return extra.get(url, httpx.Response(404))

    return handler


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(429), RateLimitedError),
        (httpx.Response(403, text="Request Rate Threshold Exceeded"), RateLimitedError),
        (httpx.Response(403, text="Undeclared Automated Tool"), AuthError),
    ],
)
async def test_http_errors_map_to_sdk_errors(
    response: httpx.Response, error: type[Exception]
) -> None:
    provider = _provider(lambda _r: response)
    with pytest.raises(error):
        await provider.reference_search(SearchRequest(query="a"))


async def test_unknown_symbol_is_not_found() -> None:
    provider = _provider(_routes({}))
    with pytest.raises(NotFoundError):
        await provider.reference_profile(SymbolRequest(symbol="ZZZZ"))
    with pytest.raises(NotFoundError):  # known symbol, no facts reported
        await provider.fundamentals_facts_asreported(
            FundamentalsRequest(symbol="AAPL", concepts=["us-gaap:Nope"])
        )


async def test_documents_only_from_sec_hosts() -> None:
    provider = _provider(_routes({}))
    for url in ("https://evil.example/x.htm", "http://www.sec.gov/x.htm", "file:///etc/passwd"):
        with pytest.raises(NotFoundError):
            await provider.filings_document(FilingDocumentRequest(url=url))


async def test_filings_list_filters_and_reuses_submissions() -> None:
    calls: list[str] = []
    sub = {
        "cik": "320193", "name": "Apple Inc.",
        "filings": {"recent": {
            "accessionNumber": ["A-3", "A-2", "A-1"],
            "filingDate": ["2024-11-01", "2024-08-02", "2023-11-03"],
            "reportDate": ["2024-09-28", "2024-06-29", ""],
            "acceptanceDateTime": ["2024-11-01T10:01:00.000Z", "", "2023-11-03T10:00:00.000Z"],
            "form": ["10-K", "10-Q", "10-K"],
            "primaryDocument": ["aapl-2024.htm", "q3.htm", ""],
            "primaryDocDescription": ["10-K", "", ""],
        }},
    }  # fmt: skip
    url = "https://data.sec.gov/submissions/CIK0000320193.json"
    handler = _routes({url: httpx.Response(200, json=sub)})

    def counting(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return handler(request)  # type: ignore[no-any-return]

    provider = _provider(counting)
    tenk = await provider.filings_list(FilingsRequest(symbol="aapl", forms=["10-K"]))
    assert [f.accession for f in tenk] == ["A-3", "A-1"]
    assert tenk[1].url.endswith("/320193/A1/A-1-index.htm")
    assert tenk[0].filed_at == datetime(2024, 11, 1, 10, 1, tzinfo=UTC)
    recent = await provider.filings_list(FilingsRequest(symbol="AAPL", since=date(2024, 1, 1)))
    assert [f.accession for f in recent] == ["A-3", "A-2"]
    assert recent[1].filed_at == parse.end_of_day_et(date(2024, 8, 2))  # no acceptance time
    assert calls.count(url) == 1


def test_config_reads_cerno_sec_user_agent() -> None:
    config, status = load_config(SecEdgarProvider, {})
    assert config is None and status.state is ProviderState.MISSING_CONFIG
    assert status.missing == ("CERNO_SEC_USER_AGENT",)
    config, status = load_config(SecEdgarProvider, {"CERNO_SEC_USER_AGENT": "no contact"})
    assert status.state is ProviderState.INVALID_CONFIG
    config, status = load_config(SecEdgarProvider, {"CERNO_SEC_USER_AGENT": UA})
    assert isinstance(config, SecEdgarConfig) and config.user_agent == UA


async def test_submissions_cache_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    from cerno.providers.builtin.sec_edgar import provider as module

    monkeypatch.setattr(module, "SUBMISSIONS_CACHED", 2)

    def handler(request: httpx.Request) -> httpx.Response:
        cik = int(str(request.url).rsplit("CIK", 1)[1].removesuffix(".json"))
        return httpx.Response(200, json={"cik": cik, "name": f"Co {cik}"})

    provider = _provider(handler)
    for cik in (1, 2, 1, 3):  # 1 is used again, so 2 is the oldest when 3 arrives
        await provider._submissions_for(cik)
    assert list(provider._submissions) == [1, 3]
