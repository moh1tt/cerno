# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic Polygon.io fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/polygon.py`
Reference: https://polygon.io/docs/stocks
The `Authorization` header is scrubbed by the contract kit.
"""

from __future__ import annotations

from cassette import interaction, write_cassette

API = "https://api.polygon.io"
P = "polygon"
MIDNIGHT_ET_NOV_2 = 1_793_595_600_000  # 2026-11-02 00:00 EST (05:00 UTC), ms

TICKER = {"ticker": "AAPL", "name": "Apple Inc.", "market": "stocks", "locale": "us", "primary_exchange": "XNAS",
          "type": "CS", "active": True, "currency_name": "usd", "cik": "0000320193", "composite_figi": "BBG000B9XRY4",
          "description": "Synthetic fixture description.", "homepage_url": "https://www.apple.com",
          "list_date": "1980-12-12", "total_employees": 164000, "sic_code": "3571",
          "sic_description": "ELECTRONIC COMPUTERS"}  # fmt: skip


def agg(i: int, c: float) -> dict[str, object]:
    return {"v": 51_000_000, "vw": c, "o": c - 1, "c": c, "h": c + 1.5, "l": c - 2,
            "t": MIDNIGHT_ET_NOV_2 + i * 86_400_000, "n": 600_000}  # fmt: skip


def page(results: object) -> dict[str, object]:
    return {"status": "OK", "request_id": "synthetic", "results": results}


def main() -> None:
    write_cassette(
        P, "healthcheck", [interaction(f"{API}/v3/reference/tickers/AAPL", {}, page(TICKER))]
    )
    write_cassette(
        P, "reference.profile", [interaction(f"{API}/v3/reference/tickers/AAPL", {}, page(TICKER))]
    )
    write_cassette(P, "bars.daily", [interaction(
        f"{API}/v2/aggs/ticker/AAPL/range/1/day/2026-11-02/2026-11-06",
        {"adjusted": "true", "sort": "asc", "limit": 50000},
        {**page([agg(0, 225.1), agg(1, 226.4), agg(2, 224.9), agg(3, 227.3), agg(4, 228.0)]),
         "ticker": "AAPL", "queryCount": 5, "resultsCount": 5, "adjusted": True},
    )])  # fmt: skip
    write_cassette(P, "corporate.splits", [interaction(f"{API}/v3/reference/splits", {"ticker": "AAPL", "limit": 1000}, page([
        {"execution_date": "2020-08-31", "id": "Ea", "split_from": 1, "split_to": 4, "ticker": "AAPL"},
        {"execution_date": "2014-06-09", "id": "Eb", "split_from": 1, "split_to": 7, "ticker": "AAPL"},
    ]))])  # fmt: skip
    write_cassette(P, "corporate.dividends", [interaction(f"{API}/v3/reference/dividends", {"ticker": "AAPL", "limit": 1000}, page([
        {"cash_amount": 0.27, "currency": "USD", "declaration_date": "2026-07-30", "dividend_type": "CD", "ex_dividend_date": "2026-08-11",
         "frequency": 4, "id": "Ec", "pay_date": "2026-08-14", "record_date": "2026-08-11", "ticker": "AAPL"},
        {"cash_amount": 0.26, "currency": "USD", "declaration_date": "2026-04-30", "dividend_type": "CD", "ex_dividend_date": "2026-05-12",
         "frequency": 4, "id": "Ed", "pay_date": "2026-05-15", "record_date": "2026-05-12", "ticker": "AAPL"},
    ]))])  # fmt: skip
    write_cassette(P, "reference.search", [interaction(
        f"{API}/v3/reference/tickers", {"search": "apple", "market": "stocks", "active": "true", "limit": 5}, page([
            {"ticker": "AAPL", "name": "Apple Inc.", "market": "stocks", "primary_exchange": "XNAS", "type": "CS", "active": True, "composite_figi": "BBG000B9XRY4"},
            {"ticker": "APLE", "name": "Apple Hospitality REIT, Inc.", "market": "stocks", "primary_exchange": "XNYS", "type": "CS", "active": True},
        ]))])  # fmt: skip
    write_cassette(P, "news.headlines", [interaction(
        f"{API}/v2/reference/news", {"order": "desc", "sort": "published_utc", "limit": 5, "ticker": "AAPL"}, page([
            {"id": "synthetic-1", "publisher": {"name": "Example Wire", "homepage_url": "https://example.com"},
             "title": "Sample headline: services growth", "author": "Staff", "published_utc": "2026-11-20T14:12:00Z",
             "article_url": "https://example.com/polygon/1", "tickers": ["AAPL", "MSFT"], "description": "Synthetic fixture text.",
             "insights": [{"ticker": "AAPL", "sentiment": "positive", "sentiment_reasoning": "Synthetic."}]},
        ]))])  # fmt: skip


if __name__ == "__main__":
    main()
