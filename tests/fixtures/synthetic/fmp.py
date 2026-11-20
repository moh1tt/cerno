# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic FMP `/stable` fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/fmp.py`
Reference: https://site.financialmodelingprep.com/developer/docs/stable
The `apikey` parameter is scrubbed by the contract kit, so URIs here omit it.
"""

from __future__ import annotations

from cassette import interaction, write_cassette

API = "https://financialmodelingprep.com/stable"
P = "fmp"

PROFILE = [{
    "symbol": "AAPL", "price": 231.4, "marketCap": 3_420_000_000_000, "beta": 1.2, "lastDividend": 1.04,
    "range": "169.2-237.5", "change": 2.5, "changePercentage": 1.09, "volume": 41_000_000, "averageVolume": 52_000_000,
    "companyName": "Apple Inc.", "currency": "USD", "cik": "0000320193", "isin": "US0378331005", "cusip": "037833100",
    "exchangeFullName": "NASDAQ Global Select", "exchange": "NASDAQ", "industry": "Consumer Electronics",
    "website": "https://www.apple.com", "description": "Synthetic fixture description.", "ceo": "Sample CEO",
    "sector": "Technology", "country": "US", "fullTimeEmployees": "164000", "phone": "", "address": "", "city": "",
    "state": "CA", "zip": "", "image": "", "ipoDate": "1980-12-12", "defaultImage": False, "isEtf": False,
    "isActivelyTrading": True, "isAdr": False, "isFund": False,
}]  # fmt: skip


def income(year: int, revenue: float) -> dict[str, object]:
    return {
        "date": f"{year}-09-27", "symbol": "AAPL", "reportedCurrency": "USD", "cik": "0000320193",
        "filingDate": f"{year}-10-31", "acceptedDate": f"{year}-10-30 18:04:43", "fiscalYear": str(year), "period": "FY",
        "revenue": revenue, "costOfRevenue": revenue * 0.54, "grossProfit": revenue * 0.46,
        "researchAndDevelopmentExpenses": revenue * 0.08, "generalAndAdministrativeExpenses": 0,
        "sellingAndMarketingExpenses": 0, "sellingGeneralAndAdministrativeExpenses": revenue * 0.065,
        "operatingIncome": revenue * 0.315, "interestExpense": 0, "incomeBeforeTax": revenue * 0.32,
        "incomeTaxExpense": revenue * 0.05, "netIncome": revenue * 0.27, "eps": 6.75, "epsDiluted": 6.72,
        "weightedAverageShsOut": 15_100_000_000, "weightedAverageShsOutDil": 15_200_000_000, "ebitda": revenue * 0.35,
    }  # fmt: skip


def balance(year: int) -> dict[str, object]:
    return {
        "date": f"{year}-09-27", "symbol": "AAPL", "reportedCurrency": "USD", "filingDate": f"{year}-10-31",
        "acceptedDate": f"{year}-10-30 18:04:43", "fiscalYear": str(year), "period": "FY",
        "cashAndCashEquivalents": 30e9, "netReceivables": 66e9, "inventory": 7e9, "totalCurrentAssets": 150e9,
        "goodwill": 0, "totalAssets": 360e9, "accountPayables": 68e9, "totalCurrentLiabilities": 175e9,
        "longTermDebt": 85e9, "totalLiabilities": 300e9, "retainedEarnings": -15e9, "totalStockholdersEquity": 60e9,
    }  # fmt: skip


def cash_flow(year: int) -> dict[str, object]:
    return {
        "date": f"{year}-09-27", "symbol": "AAPL", "reportedCurrency": "USD", "filingDate": f"{year}-10-31",
        "acceptedDate": f"{year}-10-30 18:04:43", "fiscalYear": str(year), "period": "FY",
        "netIncome": 105e9, "depreciationAndAmortization": 11e9, "stockBasedCompensation": 12e9,
        "netCashProvidedByOperatingActivities": 120e9, "operatingCashFlow": 120e9, "capitalExpenditure": -10e9,
        "netCashProvidedByInvestingActivities": -5e9, "commonStockRepurchased": -95e9, "commonDividendsPaid": -15e9,
        "netCashProvidedByFinancingActivities": -120e9, "freeCashFlow": 110e9,
    }  # fmt: skip


def quote(symbol: str, price: float, prev: float) -> list[dict[str, object]]:
    return [{
        "symbol": symbol, "name": f"Sample {symbol}", "price": price, "changePercentage": round((price / prev - 1) * 100, 3),
        "change": round(price - prev, 2), "volume": 40_000_000, "dayLow": prev - 1, "dayHigh": price + 1,
        "yearHigh": price + 20, "yearLow": price - 60, "marketCap": 1e12, "priceAvg50": price - 3,
        "priceAvg200": price - 10, "exchange": "NASDAQ", "open": prev + 0.4, "previousClose": prev,
        "timestamp": 1_795_186_800,
    }]  # fmt: skip


def eod(day: int, c: float) -> dict[str, object]:
    return {"symbol": "AAPL", "date": f"2026-11-{day:02d}", "open": c - 1, "high": c + 1.5, "low": c - 2,
            "close": c, "volume": 51_000_000, "change": 1.0, "changePercent": 0.4, "vwap": c}  # fmt: skip


def main() -> None:
    write_cassette(P, "healthcheck", [interaction(f"{API}/profile", {"symbol": "AAPL"}, PROFILE)])
    write_cassette(
        P, "reference.profile", [interaction(f"{API}/profile", {"symbol": "AAPL"}, PROFILE)]
    )
    params = {"symbol": "AAPL", "period": "annual", "limit": 5}
    write_cassette(P, "fundamentals.statements", [
        interaction(f"{API}/income-statement", params, [income(2026, 410e9), income(2025, 391e9)]),
        interaction(f"{API}/cash-flow-statement", params, [cash_flow(2026), cash_flow(2025)]),
        interaction(f"{API}/balance-sheet-statement", params, [balance(2026), balance(2025)]),
    ])  # fmt: skip
    write_cassette(P, "reference.search", [interaction(f"{API}/search-symbol", {"query": "apple", "limit": 50}, [
        {"symbol": "AAPL", "name": "Apple Inc.", "currency": "USD", "exchangeFullName": "NASDAQ Global Select", "exchange": "NASDAQ"},
        {"symbol": "AAPL.NE", "name": "Apple Inc.", "currency": "CAD", "exchangeFullName": "NEO", "exchange": "NEO"},
        {"symbol": "APLE", "name": "Apple Hospitality REIT, Inc.", "currency": "USD", "exchangeFullName": "New York Stock Exchange", "exchange": "NYSE"},
    ])])  # fmt: skip
    write_cassette(P, "quotes.snapshot", [
        interaction(f"{API}/quote", {"symbol": "AAPL"}, quote("AAPL", 231.4, 228.9)),
        interaction(f"{API}/quote", {"symbol": "MSFT"}, quote("MSFT", 452.1, 447.6)),
    ])  # fmt: skip
    write_cassette(P, "bars.daily", [interaction(
        f"{API}/historical-price-eod/full", {"symbol": "AAPL", "from": "2026-11-02", "to": "2026-11-06"},
        [eod(6, 228.0), eod(5, 227.3), eod(4, 224.9), eod(3, 226.4), eod(2, 225.1)],
    )])  # fmt: skip
    write_cassette(P, "news.headlines", [interaction(f"{API}/news/stock", {"symbols": "AAPL", "limit": 5}, [
        {"symbol": "AAPL", "publishedDate": "2026-11-20 09:12:00", "publisher": "Example Wire", "title": "Sample headline: services growth",
         "image": "", "site": "example.com", "text": "Synthetic fixture text.", "url": "https://example.com/fmp/1"},
        {"symbol": "AAPL", "publishedDate": "2026-11-19 17:45:10", "publisher": "Example Daily", "title": "Sample headline: supply update",
         "image": "", "site": "example.com", "text": "", "url": "https://example.com/fmp/2"},
    ])])  # fmt: skip
    write_cassette(P, "calendar.earnings", [interaction(f"{API}/earnings-calendar", {"from": "2026-11-16", "to": "2026-11-27"}, [
        {"symbol": "SMPL", "date": "2026-11-18", "epsActual": 1.12, "epsEstimated": 1.05, "revenueActual": 2.1e9, "revenueEstimated": 2.0e9, "lastUpdated": "2026-11-18"},
        {"symbol": "EXMP", "date": "2026-11-24", "epsActual": None, "epsEstimated": 0.42, "revenueActual": None, "revenueEstimated": 8.1e8, "lastUpdated": "2026-11-17"},
    ])])  # fmt: skip
    write_cassette(P, "estimates.consensus", [interaction(f"{API}/analyst-estimates", {"symbol": "AAPL", "period": "annual", "limit": 10}, [
        {"symbol": "AAPL", "date": "2027-09-30", "revenueLow": 420e9, "revenueHigh": 460e9, "revenueAvg": 440e9,
         "ebitdaLow": 145e9, "ebitdaHigh": 165e9, "ebitdaAvg": 155e9, "ebitLow": 0, "ebitHigh": 0, "ebitAvg": 0,
         "netIncomeLow": 0, "netIncomeHigh": 0, "netIncomeAvg": 0, "sgaExpenseLow": 0, "sgaExpenseHigh": 0, "sgaExpenseAvg": 0,
         "epsAvg": 7.9, "epsHigh": 8.4, "epsLow": 7.3, "numAnalystsRevenue": 24, "numAnalystsEps": 28},
    ])])  # fmt: skip
    write_cassette(P, "corporate.splits", [interaction(f"{API}/splits", {"symbol": "AAPL"}, [
        {"symbol": "AAPL", "date": "2020-08-31", "numerator": 4, "denominator": 1},
        {"symbol": "AAPL", "date": "2014-06-09", "numerator": 7, "denominator": 1},
    ])])  # fmt: skip
    write_cassette(P, "corporate.dividends", [interaction(f"{API}/dividends", {"symbol": "AAPL"}, [
        {"symbol": "AAPL", "date": "2026-08-11", "recordDate": "2026-08-11", "paymentDate": "2026-08-14", "declarationDate": "2026-07-30", "adjDividend": 0.27, "dividend": 0.27, "yield": 0.45, "frequency": "Quarterly"},
        {"symbol": "AAPL", "date": "2026-05-12", "recordDate": "2026-05-12", "paymentDate": "2026-05-15", "declarationDate": "2026-04-30", "adjDividend": 0.26, "dividend": 0.26, "yield": 0.47, "frequency": "Quarterly"},
    ])])  # fmt: skip


if __name__ == "__main__":
    main()
