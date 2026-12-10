# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure Alpha Vantage-JSON → core-schema conversions (no I/O).

Alpha Vantage returns numbers as strings ("None" when missing) and reports errors,
rate limits and premium-only endpoints as HTTP 200 bodies with a message key.

Statements carry no filing date. For point-in-time safety each fact's `filed_at` is the
SEC's latest regular deadline after the period end (10-K: 90 days, 10-Q: 45 days) at
23:59:59 New York, so a backtest never sees a value before it could have been public.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from cerno.plugin_sdk import (
    AuthError,
    NotFoundError,
    PlanRestrictedError,
    ProviderError,
    RateLimitedError,
)
from cerno.plugin_sdk.schemas import (
    Bar,
    FundamentalFact,
    NewsItem,
    PeriodType,
    Profile,
    Quote,
    SecurityRef,
)

NEW_YORK = ZoneInfo("America/New_York")
ANNUAL_DEADLINE = timedelta(days=90)
QUARTERLY_DEADLINE = timedelta(days=45)

INCOME: dict[str, str] = {
    "totalRevenue": "us-gaap:Revenues",
    "costOfRevenue": "us-gaap:CostOfRevenue",
    "grossProfit": "us-gaap:GrossProfit",
    "researchAndDevelopment": "us-gaap:ResearchAndDevelopmentExpense",
    "sellingGeneralAndAdministrative": "us-gaap:SellingGeneralAndAdministrativeExpense",
    "operatingIncome": "us-gaap:OperatingIncomeLoss",
    "interestExpense": "us-gaap:InterestExpense",
    "incomeBeforeTax": (
        "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    ),
    "incomeTaxExpense": "us-gaap:IncomeTaxExpenseBenefit",
    "netIncome": "us-gaap:NetIncomeLoss",
}  # fmt: skip
BALANCE: dict[str, str] = {
    "cashAndCashEquivalentsAtCarryingValue": "us-gaap:CashAndCashEquivalentsAtCarryingValue",
    "currentNetReceivables": "us-gaap:AccountsReceivableNetCurrent",
    "inventory": "us-gaap:InventoryNet",
    "totalCurrentAssets": "us-gaap:AssetsCurrent",
    "goodwill": "us-gaap:Goodwill",
    "totalAssets": "us-gaap:Assets",
    "currentAccountsPayable": "us-gaap:AccountsPayableCurrent",
    "totalCurrentLiabilities": "us-gaap:LiabilitiesCurrent",
    "longTermDebtNoncurrent": "us-gaap:LongTermDebtNoncurrent",
    "totalLiabilities": "us-gaap:Liabilities",
    "retainedEarnings": "us-gaap:RetainedEarningsAccumulatedDeficit",
    "totalShareholderEquity": "us-gaap:StockholdersEquity",
}
CASH_FLOW: dict[str, str] = {
    "depreciationDepletionAndAmortization": "us-gaap:DepreciationDepletionAndAmortization",
    "operatingCashflow": "us-gaap:NetCashProvidedByUsedInOperatingActivities",
    "capitalExpenditures": "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
    "cashflowFromInvestment": "us-gaap:NetCashProvidedByUsedInInvestingActivities",
    "paymentsForRepurchaseOfCommonStock": "us-gaap:PaymentsForRepurchaseOfCommonStock",
    "dividendPayoutCommonStock": "us-gaap:PaymentsOfDividends",
    "cashflowFromFinancing": "us-gaap:NetCashProvidedByUsedInFinancingActivities",
}
PAYMENTS = {
    "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
    "us-gaap:PaymentsForRepurchaseOfCommonStock",
    "us-gaap:PaymentsOfDividends",
}


def check(body: Any) -> Any:
    """Turn Alpha Vantage's 200-with-message bodies into SDK errors."""
    if not isinstance(body, dict):
        return body
    message = body.get("Error Message") or body.get("Information") or body.get("Note")
    if not message or len(body) > 2:
        return body
    text = str(message).lower()
    if "apikey" in text and ("invalid" in text or "missing" in text):
        raise AuthError("Alpha Vantage rejected the API key")
    if "premium" in text:
        raise PlanRestrictedError("Alpha Vantage: this needs a premium plan")
    if "rate limit" in text or "requests per day" in text or "call frequency" in text:
        raise RateLimitedError("Alpha Vantage free limit reached")
    if "invalid api call" in text:
        raise NotFoundError("Alpha Vantage has no data for this symbol")
    raise ProviderError("Alpha Vantage returned an error")


def num(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    try:
        return float(value) if isinstance(value, str) and value not in ("", "None", "-") else None
    except ValueError:
        return None


def _day(value: Any) -> date | None:
    try:
        return (
            date.fromisoformat(value[:10]) if isinstance(value, str) and len(value) >= 10 else None
        )
    except ValueError:
        return None


def _deadline(end: date, *, annual: bool) -> datetime:
    day = end + (ANNUAL_DEADLINE if annual else QUARTERLY_DEADLINE)
    return datetime.combine(day, time(23, 59, 59), NEW_YORK).astimezone(UTC)


def statement_facts(
    body: dict[str, Any], items: dict[str, str], *, period: PeriodType | None, instant: bool
) -> list[FundamentalFact]:
    annual_rows = [r for r in body.get("annualReports") or [] if isinstance(r, dict)]
    quarter_rows = [r for r in body.get("quarterlyReports") or [] if isinstance(r, dict)]
    fiscal_year_ends = {_day(r.get("fiscalDateEnding")) for r in annual_rows}
    selected: list[tuple[dict[str, Any], bool]] = []
    if period in (None, PeriodType.ANNUAL, PeriodType.INSTANT):
        selected += [(r, True) for r in annual_rows]
    if period is PeriodType.QUARTERLY:
        selected += [(r, False) for r in quarter_rows]

    out: list[FundamentalFact] = []
    for row, annual in selected:
        end = _day(row.get("fiscalDateEnding"))
        if end is None:
            continue
        is_10k = annual or end in fiscal_year_ends  # a fiscal Q4 is reported in the 10-K
        kind = (PeriodType.INSTANT if instant
                else PeriodType.ANNUAL if annual else PeriodType.QUARTERLY)  # fmt: skip
        for field, concept in items.items():
            value = num(row.get(field))
            if value is None:
                continue
            out.append(
                FundamentalFact(
                    concept=concept,
                    value=abs(value) if concept in PAYMENTS else value,
                    unit=row.get("reportedCurrency") or "USD",
                    period_type=kind,
                    period_end=end,
                    fiscal_period="FY" if annual else None,
                    filed_at=_deadline(end, annual=is_10k),
                    form="10-K" if is_10k else "10-Q",
                )
            )
    return out


def daily_bars(body: dict[str, Any]) -> list[Bar]:
    series = body.get("Time Series (Daily)")
    if not isinstance(series, dict):
        return []
    out = []
    for key, row in series.items():
        day = _day(key)
        if day is None or not isinstance(row, dict):
            continue
        o, h, lo, c = (num(row.get(k)) for k in ("1. open", "2. high", "3. low", "4. close"))
        if o is None or h is None or lo is None or c is None:
            continue
        out.append(Bar(ts=datetime.combine(day, time(), UTC), open=o, high=h, low=lo, close=c,
                       volume=num(row.get("5. volume")) or 0.0))  # fmt: skip
    return sorted(out, key=lambda b: b.ts)


def quote(body: dict[str, Any]) -> Quote | None:
    """GLOBAL_QUOTE carries strings and only the latest trading *day*, no time; the
    timestamp is that day at 00:00 UTC, matching how daily bars are stamped."""
    row = body.get("Global Quote")
    if not isinstance(row, dict):
        return None
    symbol = row.get("01. symbol")
    last = num(row.get("05. price"))
    day = _day(row.get("07. latest trading day"))
    if not symbol or last is None or day is None:
        return None
    return Quote(
        symbol=str(symbol).upper(),
        ts=datetime.combine(day, time(), UTC),
        last=last,
        open=num(row.get("02. open")),
        high=num(row.get("03. high")),
        low=num(row.get("04. low")),
        prev_close=num(row.get("08. previous close")),
        volume=num(row.get("06. volume")),
    )


def profile(body: dict[str, Any]) -> Profile | None:
    if not body.get("Symbol") or not body.get("Name"):
        return None
    clean = {k: v for k, v in body.items() if isinstance(v, str) and v not in ("", "None", "-")}
    return Profile(
        symbol=clean["Symbol"].upper(),
        name=clean["Name"],
        cik=clean.get("CIK"),
        exchange=clean.get("Exchange"),
        country=clean.get("Country"),
        currency=clean.get("Currency"),
        sector=clean.get("Sector", "").title() or None,
        industry=clean.get("Industry", "").title() or None,
        description=clean.get("Description"),
        website=clean.get("OfficialSite"),
    )


def search(body: dict[str, Any], limit: int) -> list[SecurityRef]:
    types = {"Equity": "common", "ETF": "etf", "Mutual Fund": "fund"}
    out = []
    for row in body.get("bestMatches") or []:
        if not isinstance(row, dict) or row.get("4. region") != "United States":
            continue
        symbol = row.get("1. symbol")
        if not symbol:
            continue
        out.append(SecurityRef(symbol=str(symbol).upper(), name=row.get("2. name") or symbol,
                               security_type=types.get(row.get("3. type") or "")))  # fmt: skip
        if len(out) >= limit:
            break
    return out


def news(body: dict[str, Any], focus: str | None) -> list[NewsItem]:
    """`time_published` is "YYYYMMDDTHHMMSS" with no zone and none documented. It is read
    as New York time: if it is really UTC, items look a few hours later than they were,
    never earlier, so point-in-time queries can't see the future. Sentiment: the focus
    ticker's score when one symbol was asked for, else the article's overall score."""
    out = []
    for row in body.get("feed") or []:
        if not isinstance(row, dict) or not row.get("title") or not row.get("url"):
            continue
        try:
            published = datetime.strptime(str(row.get("time_published")), "%Y%m%dT%H%M%S")
        except ValueError:
            continue
        tickers = [t for t in row.get("ticker_sentiment") or [] if isinstance(t, dict)]
        score = num(row.get("overall_sentiment_score"))
        if focus is not None:
            score = next((num(t.get("ticker_sentiment_score")) for t in tickers
                          if t.get("ticker") == focus), score)  # fmt: skip
        out.append(
            NewsItem(
                id=f"alphavantage:{row['url']}",
                title=row["title"],
                url=row["url"],
                published_at=published.replace(tzinfo=NEW_YORK).astimezone(UTC),
                source=row.get("source") or None,
                summary=row.get("summary") or None,
                symbols=sorted({str(t.get("ticker")).upper() for t in tickers if t.get("ticker")}),
                provider_sentiment=None if score is None else max(-1.0, min(1.0, score)),
            )
        )
    return out
