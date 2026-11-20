# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic Finnhub fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/finnhub.py`
Reference: https://finnhub.io/docs/api
"""

from __future__ import annotations

from cassette import interaction, write_cassette, write_frames

API = "https://finnhub.io/api/v1"
P = "finnhub"
T0 = 1_795_186_800  # 2026-11-20 15:00 UTC


def quote(c: float, o: float, pc: float) -> dict[str, float | int]:
    return {"c": c, "d": round(c - pc, 2), "dp": round((c / pc - 1) * 100, 4), "h": c + 1.2,
            "l": o - 0.9, "o": o, "pc": pc, "t": T0}  # fmt: skip


def main() -> None:
    write_cassette(
        P,
        "healthcheck",
        [interaction(f"{API}/quote", {"symbol": "AAPL"}, quote(231.4, 229.8, 228.9))],
    )
    write_cassette(P, "quotes.snapshot", [
        interaction(f"{API}/quote", {"symbol": "AAPL"}, quote(231.4, 229.8, 228.9)),
        interaction(f"{API}/quote", {"symbol": "MSFT"}, quote(452.1, 449.0, 447.6)),
        # Finnhub answers unknown symbols with zeros rather than 404.
        interaction(f"{API}/quote", {"symbol": "ZZZZ"}, {"c": 0, "d": None, "dp": None, "h": 0, "l": 0, "o": 0, "pc": 0, "t": 0}),
    ])  # fmt: skip
    write_cassette(P, "reference.search", [interaction(f"{API}/search", {"q": "apple", "exchange": "US"}, {
        "count": 4,
        "result": [
            {"description": "APPLE INC", "displaySymbol": "AAPL", "symbol": "AAPL", "type": "Common Stock"},
            {"description": "APPLE HOSPITALITY REIT INC", "displaySymbol": "APLE", "symbol": "APLE", "type": "REIT"},
            {"description": "APPLE INC", "displaySymbol": "AAPL.MX", "symbol": "AAPL.MX", "type": "Common Stock"},
            {"description": "SAMPLE APPLE ETF", "displaySymbol": "APLX", "symbol": "APLX", "type": "ETP"},
        ],
    })])  # fmt: skip
    write_cassette(P, "reference.profile", [interaction(f"{API}/stock/profile2", {"symbol": "AAPL"}, {
        "country": "US", "currency": "USD", "exchange": "NASDAQ NMS - GLOBAL MARKET",
        "finnhubIndustry": "Technology", "ipo": "1980-12-12", "logo": "", "marketCapitalization": 3_400_000,
        "name": "Apple Inc", "phone": "", "shareOutstanding": 14_800, "ticker": "AAPL",
        "weburl": "https://www.apple.com/",
    })])  # fmt: skip
    write_cassette(P, "news.headlines", [interaction(
        f"{API}/company-news", {"symbol": "AAPL", "from": "2026-11-16", "to": "2026-11-20"}, [
            {"category": "company", "datetime": T0 - 3600, "headline": "Sample headline: supplier expands capacity",
             "id": 9001, "image": "", "related": "AAPL", "source": "Example Wire",
             "summary": "Synthetic fixture text.", "url": "https://example.com/news/9001"},
            {"category": "company", "datetime": T0 - 90_000, "headline": "Sample headline: analyst day recap",
             "id": 9002, "image": "", "related": "AAPL,MSFT", "source": "Example Daily",
             "summary": "", "url": "https://example.com/news/9002"},
            {"category": "company", "datetime": T0 - 900_000, "headline": "Older than the window",
             "id": 9003, "image": "", "related": "AAPL", "source": "Example Daily",
             "summary": "", "url": "https://example.com/news/9003"},
        ],
    )])  # fmt: skip
    write_cassette(P, "calendar.earnings", [interaction(
        f"{API}/calendar/earnings", {"from": "2026-11-16", "to": "2026-11-27"}, {"earningsCalendar": [
            {"date": "2026-11-18", "epsActual": 1.12, "epsEstimate": 1.05, "hour": "amc", "quarter": 3,
             "revenueActual": None, "revenueEstimate": None, "symbol": "SMPL", "year": 2026},
            {"date": "2026-11-24", "epsActual": None, "epsEstimate": 0.42, "hour": "bmo", "quarter": 3,
             "revenueActual": None, "revenueEstimate": None, "symbol": "EXMP", "year": 2026},
            {"date": "2026-11-25", "epsActual": None, "epsEstimate": None, "hour": "", "quarter": 3,
             "revenueActual": None, "revenueEstimate": None, "symbol": "DEMO", "year": 2026},
        ]},
    )])  # fmt: skip
    write_cassette(P, "estimates.surprises", [interaction(f"{API}/stock/earnings", {"symbol": "AAPL"}, [
        {"actual": 1.71, "estimate": 1.66, "period": "2026-09-30", "quarter": 4, "surprise": 0.05,
         "surprisePercent": 3.01, "symbol": "AAPL", "year": 2026},
        {"actual": 1.48, "estimate": 1.45, "period": "2026-06-30", "quarter": 3, "surprise": 0.03,
         "surprisePercent": 2.07, "symbol": "AAPL", "year": 2026},
    ])])  # fmt: skip
    write_cassette(P, "ownership.insiders", [interaction(
        f"{API}/stock/insider-transactions", {"symbol": "AAPL"}, {"symbol": "AAPL", "data": [
            {"name": "SAMPLE PERSON A", "share": 120_000, "change": -15_000, "filingDate": "2026-11-12",
             "transactionDate": "2026-11-10", "transactionCode": "S", "transactionPrice": 228.5,
             "currency": "USD", "isDerivative": False, "id": "s1", "source": "4"},
            {"name": "SAMPLE PERSON B", "share": 40_000, "change": 40_000, "filingDate": "2026-11-05",
             "transactionDate": "2026-11-03", "transactionCode": "M", "transactionPrice": 0,
             "currency": "USD", "isDerivative": False, "id": "s2", "source": "4"},
        ]},
    )])  # fmt: skip
    ms = T0 * 1000
    write_frames(P, "quotes.stream", [
        {"type": "ping"},
        {"type": "trade", "data": [
            {"p": 231.41, "s": "AAPL", "t": ms + 10, "v": 100, "c": ["1"]},
            {"p": 231.43, "s": "AAPL", "t": ms + 25, "v": 50, "c": ["1"]},
            {"p": 452.10, "s": "MSFT", "t": ms + 30, "v": 10, "c": ["1"]},
        ]},
        {"type": "trade", "data": [{"p": 231.39, "s": "AAPL", "t": ms + 1200, "v": 300, "c": ["1"]}]},
        {"type": "ping"},
    ])  # fmt: skip


if __name__ == "__main__":
    main()
