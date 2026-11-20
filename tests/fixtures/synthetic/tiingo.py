# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic Tiingo fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/tiingo.py`
Reference: https://www.tiingo.com/documentation/general/overview
The `Authorization` header is scrubbed by the contract kit.
"""

from __future__ import annotations

from cassette import interaction, write_cassette

API = "https://api.tiingo.com"
P = "tiingo"


def day(
    d: str, c: float, *, div: float = 0.0, split: float = 1.0, adj: float = 1.0
) -> dict[str, object]:
    return {"date": f"{d}T00:00:00.000Z", "close": c, "high": c + 1, "low": c - 1.5, "open": c - 0.5,
            "volume": 50_000_000, "adjClose": c * adj, "adjHigh": (c + 1) * adj, "adjLow": (c - 1.5) * adj,
            "adjOpen": (c - 0.5) * adj, "adjVolume": 50_000_000, "divCash": div, "splitFactor": split}  # fmt: skip


def main() -> None:
    write_cassette(
        P,
        "healthcheck",
        [interaction(f"{API}/api/test", {}, {"message": "You successfully sent a request"})],
    )
    write_cassette(P, "bars.daily", [interaction(
        f"{API}/tiingo/daily/AAPL/prices", {"startDate": "2026-11-02", "endDate": "2026-11-06"},
        [day("2026-11-02", 225.1), day("2026-11-03", 226.4), day("2026-11-04", 224.9),
         day("2026-11-05", 227.3), day("2026-11-06", 228.0)],
    )])  # fmt: skip
    write_cassette(P, "bars.intraday", [interaction(
        f"{API}/iex/AAPL/prices",
        {"startDate": "2026-11-20", "endDate": "2026-11-20", "resampleFreq": "5min", "columns": "open,high,low,close,volume"},
        [{"date": "2026-11-20T14:30:00.000Z", "open": 229.0, "high": 229.8, "low": 228.7, "close": 229.5, "volume": 120_000},
         {"date": "2026-11-20T14:35:00.000Z", "open": 229.5, "high": 230.1, "low": 229.2, "close": 229.9, "volume": 98_000}],
    )])  # fmt: skip
    write_cassette(P, "quotes.snapshot", [interaction(f"{API}/iex", {"tickers": "AAPL,MSFT"}, [
        {"ticker": "AAPL", "timestamp": "2026-11-20T15:00:00.123456789+00:00", "lastSaleTimestamp": "2026-11-20T14:59:59.987654321+00:00",
         "last": 231.4, "tngoLast": 231.4, "prevClose": 228.9, "open": 229.3, "high": 232.0, "low": 228.6, "mid": 231.41,
         "volume": 0, "bidSize": 100, "bidPrice": 231.39, "askSize": 200, "askPrice": 231.43, "lastSize": 50},
        {"ticker": "MSFT", "timestamp": "2026-11-20T15:00:00.000000+00:00", "lastSaleTimestamp": None, "last": None,
         "tngoLast": 452.1, "prevClose": 447.6, "open": 448.0, "high": 453.2, "low": 447.9, "mid": None,
         "volume": 0, "bidSize": None, "bidPrice": None, "askSize": None, "askPrice": None, "lastSize": None},
    ])])  # fmt: skip
    history = [day("2020-08-27", 500.0, adj=0.25), day("2020-08-28", 499.2, adj=0.25),
               day("2020-08-31", 129.0, split=4.0), day("2026-08-11", 220.0, div=0.27),
               day("2026-08-12", 221.0)]  # fmt: skip
    write_cassette(
        P,
        "corporate.splits",
        [
            interaction(
                f"{API}/tiingo/daily/AAPL/prices",
                {"startDate": "1990-01-01", "endDate": "2026-11-20"},
                history,
            )
        ],
    )
    write_cassette(
        P,
        "corporate.dividends",
        [
            interaction(
                f"{API}/tiingo/daily/AAPL/prices",
                {"startDate": "1990-01-01", "endDate": "2026-11-20"},
                history,
            )
        ],
    )
    write_cassette(P, "reference.profile", [interaction(f"{API}/tiingo/daily/AAPL", {}, {
        "ticker": "AAPL", "name": "Apple Inc", "exchangeCode": "NASDAQ", "startDate": "1980-12-12",
        "endDate": "2026-11-19", "description": "Synthetic fixture description."})])  # fmt: skip
    write_cassette(P, "reference.search", [interaction(f"{API}/tiingo/utilities/search", {"query": "apple", "limit": 50}, [
        {"ticker": "AAPL", "name": "Apple Inc", "assetType": "Stock", "isActive": True, "permaTicker": "US000000000038", "openFIGI": "BBG000B9XRY4", "countryCode": "US"},
        {"ticker": "APLE", "name": "Apple Hospitality REIT Inc", "assetType": "Stock", "isActive": True, "permaTicker": "US000000012345", "openFIGI": None, "countryCode": "US"},
        {"ticker": "APC", "name": "Apple Inc (Frankfurt)", "assetType": "Stock", "isActive": True, "permaTicker": "DE000000000001", "openFIGI": None, "countryCode": "DE"},
    ])])  # fmt: skip
    write_cassette(P, "news.headlines", [interaction(f"{API}/tiingo/news", {"limit": 5, "tickers": "aapl"}, [
        {"id": 90000001, "title": "Sample headline: services growth", "url": "https://example.com/tiingo/1",
         "description": "Synthetic fixture text.", "publishedDate": "2026-11-20T14:12:00Z", "crawlDate": "2026-11-20T14:13:02.5Z",
         "source": "example.com", "tickers": ["aapl", "msft"], "tags": ["Technology"]},
    ])])  # fmt: skip


if __name__ == "__main__":
    main()
