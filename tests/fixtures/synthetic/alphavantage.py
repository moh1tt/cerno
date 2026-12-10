# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic Alpha Vantage fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/alphavantage.py`
Reference: https://www.alphavantage.co/documentation/
The `apikey` parameter is scrubbed by the contract kit, so URIs here omit it.
"""

from __future__ import annotations

from cassette import interaction, write_cassette

Q = "https://www.alphavantage.co/query"
P = "alphavantage"


def report(end: str, **fields: str) -> dict[str, str]:
    return {"fiscalDateEnding": end, "reportedCurrency": "USD", **fields}


def income(end: str, revenue: int) -> dict[str, str]:
    return report(end, totalRevenue=str(revenue), costOfRevenue=str(revenue * 54 // 100), grossProfit=str(revenue * 46 // 100),
                  researchAndDevelopment=str(revenue * 8 // 100), sellingGeneralAndAdministrative="None",
                  operatingIncome=str(revenue * 31 // 100), interestExpense="None", incomeBeforeTax=str(revenue * 32 // 100),
                  incomeTaxExpense=str(revenue * 5 // 100), netIncome=str(revenue * 27 // 100), ebitda=str(revenue * 35 // 100))  # fmt: skip


def cash(end: str) -> dict[str, str]:
    return report(end, operatingCashflow="120000000000", depreciationDepletionAndAmortization="11000000000",
                  capitalExpenditures="10000000000", cashflowFromInvestment="-5000000000",
                  paymentsForRepurchaseOfCommonStock="95000000000", dividendPayoutCommonStock="15000000000",
                  cashflowFromFinancing="-120000000000")  # fmt: skip


def balance(end: str) -> dict[str, str]:
    return report(end, totalAssets="360000000000", totalCurrentAssets="150000000000", cashAndCashEquivalentsAtCarryingValue="30000000000",
                  inventory="7000000000", currentNetReceivables="66000000000", goodwill="None", totalLiabilities="300000000000",
                  totalCurrentLiabilities="175000000000", currentAccountsPayable="68000000000", longTermDebtNoncurrent="85000000000",
                  retainedEarnings="-15000000000", totalShareholderEquity="60000000000")  # fmt: skip


def bar(c: float) -> dict[str, str]:
    return {
        "1. open": f"{c - 1:.4f}",
        "2. high": f"{c + 1.5:.4f}",
        "3. low": f"{c - 2:.4f}",
        "4. close": f"{c:.4f}",
        "5. volume": "51000000",
    }


def main() -> None:
    write_cassette(
        P,
        "healthcheck",
        [interaction(Q, {"function": "SYMBOL_SEARCH", "keywords": "AAPL"}, {"bestMatches": []})],
    )
    write_cassette(P, "fundamentals.statements", [
        interaction(Q, {"function": "INCOME_STATEMENT", "symbol": "AAPL"}, {"symbol": "AAPL",
            "annualReports": [income("2026-09-30", 410_000_000_000), income("2025-09-30", 391_000_000_000)],
            "quarterlyReports": [income("2026-09-30", 102_000_000_000), income("2026-06-30", 94_000_000_000)]}),
        interaction(Q, {"function": "CASH_FLOW", "symbol": "AAPL"}, {"symbol": "AAPL",
            "annualReports": [cash("2026-09-30"), cash("2025-09-30")], "quarterlyReports": [cash("2026-09-30")]}),
        interaction(Q, {"function": "BALANCE_SHEET", "symbol": "AAPL"}, {"symbol": "AAPL",
            "annualReports": [balance("2026-09-30"), balance("2025-09-30")], "quarterlyReports": [balance("2026-09-30")]}),
    ])  # fmt: skip
    write_cassette(P, "bars.daily", [interaction(Q, {"function": "TIME_SERIES_DAILY", "symbol": "AAPL", "outputsize": "compact"}, {
        "Meta Data": {"1. Information": "Daily Prices (open, high, low, close) and Volumes", "2. Symbol": "AAPL",
                      "3. Last Refreshed": "2026-11-19", "4. Output Size": "Compact", "5. Time Zone": "US/Eastern"},
        "Time Series (Daily)": {"2026-11-09": bar(229.4), "2026-11-06": bar(228.0), "2026-11-05": bar(227.3),
                                "2026-11-04": bar(224.9), "2026-11-03": bar(226.4), "2026-11-02": bar(225.1),
                                "2026-10-30": bar(223.0)},
    })])  # fmt: skip
    write_cassette(P, "quotes.snapshot", [interaction(Q, {"function": "GLOBAL_QUOTE", "symbol": "AAPL"}, {
        "Global Quote": {
            "01. symbol": "AAPL", "02. open": "225.1000", "03. high": "229.9000", "04. low": "224.5000",
            "05. price": "229.4000", "06. volume": "51000000", "07. latest trading day": "2026-11-19",
            "08. previous close": "228.0000", "09. change": "1.4000", "10. change percent": "0.6140%",
        },
    })])  # fmt: skip
    write_cassette(P, "reference.profile", [interaction(Q, {"function": "OVERVIEW", "symbol": "AAPL"}, {
        "Symbol": "AAPL", "AssetType": "Common Stock", "Name": "Apple Inc", "Description": "Synthetic fixture description.",
        "CIK": "320193", "Exchange": "NASDAQ", "Currency": "USD", "Country": "USA", "Sector": "TECHNOLOGY",
        "Industry": "ELECTRONIC COMPUTERS", "OfficialSite": "https://www.apple.com", "FiscalYearEnd": "September",
        "MarketCapitalization": "3420000000000", "PERatio": "34.1", "DividendYield": "None",
    })])  # fmt: skip
    write_cassette(P, "reference.search", [interaction(Q, {"function": "SYMBOL_SEARCH", "keywords": "apple"}, {"bestMatches": [
        {"1. symbol": "AAPL", "2. name": "Apple Inc", "3. type": "Equity", "4. region": "United States", "5. marketOpen": "09:30",
         "6. marketClose": "16:00", "7. timezone": "UTC-04", "8. currency": "USD", "9. matchScore": "1.0000"},
        {"1. symbol": "APC.DEX", "2. name": "Apple Inc", "3. type": "Equity", "4. region": "XETRA", "5. marketOpen": "08:00",
         "6. marketClose": "20:00", "7. timezone": "UTC+02", "8. currency": "EUR", "9. matchScore": "0.7273"},
    ]})])  # fmt: skip
    write_cassette(P, "news.headlines", [interaction(Q, {"function": "NEWS_SENTIMENT", "limit": 50, "sort": "LATEST", "tickers": "AAPL"}, {
        "items": "2", "sentiment_score_definition": "x <= -0.35: Bearish; ...", "relevance_score_definition": "0 < x <= 1",
        "feed": [
            {"title": "Sample headline: services growth", "url": "https://example.com/av/1", "time_published": "20261120T091200",
             "authors": ["Staff"], "summary": "Synthetic fixture text.", "source": "Example Wire", "overall_sentiment_score": 0.21,
             "overall_sentiment_label": "Somewhat-Bullish", "ticker_sentiment": [
                 {"ticker": "AAPL", "relevance_score": "0.81", "ticker_sentiment_score": "0.334", "ticker_sentiment_label": "Somewhat-Bullish"},
                 {"ticker": "MSFT", "relevance_score": "0.12", "ticker_sentiment_score": "-0.05", "ticker_sentiment_label": "Neutral"}]},
            {"title": "Sample headline: supply update", "url": "https://example.com/av/2", "time_published": "20261119T174510",
             "authors": [], "summary": "", "source": "Example Daily", "overall_sentiment_score": -0.08,
             "overall_sentiment_label": "Neutral", "ticker_sentiment": []},
        ],
    })])  # fmt: skip


if __name__ == "__main__":
    main()
