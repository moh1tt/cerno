# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic Alpaca fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/alpaca.py`
Reference: https://docs.alpaca.markets/reference/stockbars
"""

from __future__ import annotations

from cassette import interaction, write_cassette, write_frames

DATA = "https://data.alpaca.markets"
PAPER = "https://paper-api.alpaca.markets"
P = "alpaca"


def snap(price: float, prev: float) -> dict[str, object]:
    return {
        "latestTrade": {
            "t": "2026-11-20T14:59:58.123456789Z",
            "x": "V",
            "p": price,
            "s": 100,
            "c": ["@"],
            "i": 1,
            "z": "C",
        },
        "latestQuote": {
            "t": "2026-11-20T14:59:59.5Z",
            "ax": "V",
            "ap": price + 0.02,
            "as": 2,
            "bx": "V",
            "bp": price - 0.02,
            "bs": 3,
            "c": ["R"],
            "z": "C",
        },
        "minuteBar": {
            "t": "2026-11-20T14:59:00Z",
            "o": price,
            "h": price,
            "l": price,
            "c": price,
            "v": 900,
            "n": 9,
            "vw": price,
        },
        "dailyBar": {
            "t": "2026-11-20T05:00:00Z",
            "o": prev + 0.5,
            "h": price + 1,
            "l": prev - 0.4,
            "c": price,
            "v": 812_000,
            "n": 9000,
            "vw": price,
        },
        "prevDailyBar": {
            "t": "2026-11-19T05:00:00Z",
            "o": prev - 1,
            "h": prev + 1,
            "l": prev - 2,
            "c": prev,
            "v": 950_000,
            "n": 9900,
            "vw": prev,
        },
    }


def bar(day: int, c: float) -> dict[str, object]:
    return {
        "t": f"2026-11-{day:02d}T05:00:00Z",
        "o": c - 1,
        "h": c + 1.5,
        "l": c - 2,
        "c": c,
        "v": 52_000_000,
        "n": 600_000,
        "vw": c,
    }


ASSETS = interaction(f"{PAPER}/v2/assets", {"status": "active", "asset_class": "us_equity"}, [
    {"id": "a1", "class": "us_equity", "exchange": "NASDAQ", "symbol": "AAPL", "name": "Apple Inc. Common Stock", "status": "active", "tradable": True},
    {"id": "a2", "class": "us_equity", "exchange": "NYSE", "symbol": "APLE", "name": "Apple Hospitality REIT, Inc. Common Shares", "status": "active", "tradable": True},
    {"id": "a3", "class": "us_equity", "exchange": "ARCA", "symbol": "SPY", "name": "SPDR S&P 500 ETF Trust", "status": "active", "tradable": True},
    {"id": "a4", "class": "us_equity", "exchange": "OTC", "symbol": "SMPLQ", "name": "Sample Pink Sheet Co", "status": "active", "tradable": False},
    {"id": "a5", "class": "crypto", "exchange": "CRYPTO", "symbol": "BTC/USD", "name": "Bitcoin", "status": "active", "tradable": True},
])  # fmt: skip


def main() -> None:
    write_cassette(P, "healthcheck", [
        interaction(f"{DATA}/v2/stocks/snapshots", {"symbols": "AAPL", "feed": "sip"},
                    {"message": "subscription does not permit querying recent SIP data"}, status=403),
        interaction(f"{DATA}/v2/stocks/snapshots", {"symbols": "AAPL", "feed": "iex"}, {"AAPL": snap(231.4, 228.9)}),
    ])  # fmt: skip
    write_cassette(P, "quotes.snapshot", [interaction(
        f"{DATA}/v2/stocks/snapshots", {"symbols": "AAPL,MSFT,ZZZZ", "feed": "iex"},
        {"AAPL": snap(231.4, 228.9), "MSFT": snap(452.1, 447.6)},
    )])  # fmt: skip
    base = {"timeframe": "1Day", "start": "2026-11-02T00:00:00Z", "end": "2026-11-06T23:59:59Z",
            "adjustment": "split", "feed": "sip", "limit": 10000}  # fmt: skip
    write_cassette(P, "bars.daily", [
        interaction(f"{DATA}/v2/stocks/AAPL/bars", base,
                    {"bars": [bar(2, 225.1), bar(3, 226.4), bar(4, 224.9)], "symbol": "AAPL", "next_page_token": "QUFQTHwy"}),
        interaction(f"{DATA}/v2/stocks/AAPL/bars", {**base, "page_token": "QUFQTHwy"},
                    {"bars": [bar(5, 227.3), bar(6, 228.0)], "symbol": "AAPL", "next_page_token": None}),
    ])  # fmt: skip
    write_cassette(P, "bars.intraday", [interaction(
        f"{DATA}/v2/stocks/AAPL/bars",
        {"timeframe": "5Min", "start": "2026-11-20T14:30:00Z", "end": "2026-11-20T14:44:00Z",
         "adjustment": "split", "feed": "sip", "limit": 10000},
        {"bars": [
            {"t": "2026-11-20T14:30:00Z", "o": 229.8, "h": 230.6, "l": 229.5, "c": 230.4, "v": 1_200_000, "n": 9000, "vw": 230.1},
            {"t": "2026-11-20T14:35:00Z", "o": 230.4, "h": 231.0, "l": 230.2, "c": 230.9, "v": 640_000, "n": 5100, "vw": 230.7},
            {"t": "2026-11-20T14:40:00Z", "o": 230.9, "h": 231.2, "l": 230.6, "c": 231.1, "v": 510_000, "n": 4300, "vw": 230.9},
        ], "symbol": "AAPL", "next_page_token": None},
    )])  # fmt: skip
    write_cassette(P, "news.headlines", [interaction(
        f"{DATA}/v1beta1/news", {"limit": 2, "sort": "desc", "symbols": "AAPL"},
        {"news": [
            {"id": 7001, "headline": "Sample headline: product event scheduled", "author": "Example Author",
             "created_at": "2026-11-20T13:05:00Z", "updated_at": "2026-11-20T13:05:00Z", "summary": "Synthetic fixture text.",
             "content": "", "url": "https://example.com/alpaca/7001", "images": [], "symbols": ["AAPL"], "source": "benzinga"},
            {"id": 7002, "headline": "Sample headline: sector roundup", "author": "Example Author",
             "created_at": "2026-11-19T21:40:00Z", "updated_at": "2026-11-19T21:40:00Z", "summary": "",
             "content": "", "url": "https://example.com/alpaca/7002", "images": [], "symbols": ["MSFT", "AAPL"], "source": "benzinga"},
        ], "next_page_token": "MTcwMDI="},
    )])  # fmt: skip
    write_cassette(P, "reference.universe", [ASSETS])
    write_cassette(P, "reference.search", [ASSETS])
    actions = {"start": "2020-01-01", "end": "2026-11-20", "limit": 1000, "symbols": "AAPL"}
    write_cassette(P, "corporate.splits", [interaction(
        f"{DATA}/v1beta1/corporate-actions", {**actions, "types": "forward_split,reverse_split"},
        {"corporate_actions": {"forward_splits": [
            {"id": "s1", "symbol": "AAPL", "new_rate": 4, "old_rate": 1, "process_date": "2020-08-31", "ex_date": "2020-08-31", "record_date": "2020-08-24", "payable_date": "2020-08-28"},
        ]}, "next_page_token": None},
    )])  # fmt: skip
    write_cassette(P, "corporate.dividends", [interaction(
        f"{DATA}/v1beta1/corporate-actions", {**actions, "types": "cash_dividend"},
        {"corporate_actions": {"cash_dividends": [
            {"id": "d2", "symbol": "AAPL", "rate": 0.27, "special": False, "foreign": False, "process_date": "2026-08-11", "ex_date": "2026-08-11", "record_date": "2026-08-11", "payable_date": "2026-08-14"},
            {"id": "d1", "symbol": "AAPL", "rate": 0.26, "special": False, "foreign": False, "process_date": "2026-05-12", "ex_date": "2026-05-12", "record_date": "2026-05-12", "payable_date": "2026-05-15"},
        ]}, "next_page_token": None},
    )])  # fmt: skip
    write_frames(P, "quotes.stream", [
        [{"T": "success", "msg": "connected"}],
        [{"T": "success", "msg": "authenticated"}],
        [{"T": "subscription", "trades": ["AAPL", "MSFT"], "quotes": ["AAPL", "MSFT"], "bars": []}],
        [{"T": "q", "S": "AAPL", "bx": "V", "bp": 231.38, "bs": 2, "ax": "V", "ap": 231.42, "as": 1, "t": "2026-11-20T15:00:00.100Z", "c": ["R"], "z": "C"},
         {"T": "t", "S": "AAPL", "i": 11, "x": "V", "p": 231.41, "s": 100, "t": "2026-11-20T15:00:00.120123456Z", "c": ["@"], "z": "C"}],
        [{"T": "t", "S": "MSFT", "i": 12, "x": "V", "p": 452.1, "s": 10, "t": "2026-11-20T15:00:00.300Z", "c": ["@"], "z": "C"}],
        [{"T": "t", "S": "AAPL", "i": 13, "x": "V", "p": 231.39, "s": 50, "t": "2026-11-20T15:00:01.000Z", "c": ["@"], "z": "C"}],
    ])  # fmt: skip


if __name__ == "__main__":
    main()
