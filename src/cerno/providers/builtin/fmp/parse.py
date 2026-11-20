# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure FMP-JSON → core-schema conversions (no I/O).

Statement line items map to the matching US-GAAP tag so they line up with SEC facts.
Items without a clean GAAP equivalent (EBITDA, free cash flow) are left out; the open
concept map (`data/xbrl_map.yaml`, P1-03) will own standardized ids.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo

from cerno.plugin_sdk import AuthError, PlanRestrictedError, ProviderError, RateLimitedError
from cerno.plugin_sdk.schemas import (
    Bar,
    Dividend,
    EarningsEvent,
    EstimateConsensus,
    FundamentalFact,
    NewsItem,
    PeriodType,
    Profile,
    Quote,
    SecurityRef,
    Split,
)

NEW_YORK = ZoneInfo("America/New_York")
US_EXCHANGES = {"NASDAQ", "NYSE", "AMEX", "NYSE ARCA", "CBOE", "BATS"}

# FMP field → (us-gaap concept, unit, sign). sign=-1 flips FMP's negative outflows to GAAP's
# positive "Payments…" convention.
Item = tuple[str, str, int]
INCOME: dict[str, Item] = {
    "revenue": ("us-gaap:Revenues", "USD", 1),
    "costOfRevenue": ("us-gaap:CostOfRevenue", "USD", 1),
    "grossProfit": ("us-gaap:GrossProfit", "USD", 1),
    "researchAndDevelopmentExpenses": ("us-gaap:ResearchAndDevelopmentExpense", "USD", 1),
    "sellingGeneralAndAdministrativeExpenses": (
        "us-gaap:SellingGeneralAndAdministrativeExpense", "USD", 1),
    "operatingIncome": ("us-gaap:OperatingIncomeLoss", "USD", 1),
    "interestExpense": ("us-gaap:InterestExpense", "USD", 1),
    "incomeBeforeTax": (
        "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "USD", 1),
    "incomeTaxExpense": ("us-gaap:IncomeTaxExpenseBenefit", "USD", 1),
    "netIncome": ("us-gaap:NetIncomeLoss", "USD", 1),
    "eps": ("us-gaap:EarningsPerShareBasic", "USD/shares", 1),
    "epsDiluted": ("us-gaap:EarningsPerShareDiluted", "USD/shares", 1),
    "weightedAverageShsOut": ("us-gaap:WeightedAverageNumberOfSharesOutstandingBasic", "shares", 1),
    "weightedAverageShsOutDil": (
        "us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding", "shares", 1),
}  # fmt: skip
BALANCE: dict[str, Item] = {
    "cashAndCashEquivalents": ("us-gaap:CashAndCashEquivalentsAtCarryingValue", "USD", 1),
    "netReceivables": ("us-gaap:AccountsReceivableNetCurrent", "USD", 1),
    "inventory": ("us-gaap:InventoryNet", "USD", 1),
    "totalCurrentAssets": ("us-gaap:AssetsCurrent", "USD", 1),
    "goodwill": ("us-gaap:Goodwill", "USD", 1),
    "totalAssets": ("us-gaap:Assets", "USD", 1),
    "accountPayables": ("us-gaap:AccountsPayableCurrent", "USD", 1),
    "totalCurrentLiabilities": ("us-gaap:LiabilitiesCurrent", "USD", 1),
    "longTermDebt": ("us-gaap:LongTermDebtNoncurrent", "USD", 1),
    "totalLiabilities": ("us-gaap:Liabilities", "USD", 1),
    "retainedEarnings": ("us-gaap:RetainedEarningsAccumulatedDeficit", "USD", 1),
    "totalStockholdersEquity": ("us-gaap:StockholdersEquity", "USD", 1),
}
CASH_FLOW: dict[str, Item] = {
    "depreciationAndAmortization": ("us-gaap:DepreciationDepletionAndAmortization", "USD", 1),
    "stockBasedCompensation": ("us-gaap:ShareBasedCompensation", "USD", 1),
    "netCashProvidedByOperatingActivities": (
        "us-gaap:NetCashProvidedByUsedInOperatingActivities", "USD", 1),
    "capitalExpenditure": ("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", "USD", -1),
    "netCashProvidedByInvestingActivities": (
        "us-gaap:NetCashProvidedByUsedInInvestingActivities", "USD", 1),
    "commonStockRepurchased": ("us-gaap:PaymentsForRepurchaseOfCommonStock", "USD", -1),
    "commonDividendsPaid": ("us-gaap:PaymentsOfDividends", "USD", -1),
    "netCashProvidedByFinancingActivities": (
        "us-gaap:NetCashProvidedByUsedInFinancingActivities", "USD", 1),
}  # fmt: skip


def check(body: Any) -> Any:
    """FMP sometimes answers 200 with {"Error Message": ...}; turn that into an SDK error."""
    if isinstance(body, dict) and (msg := body.get("Error Message") or body.get("error")):
        text = str(msg).lower()
        if "limit reach" in text:
            raise RateLimitedError("FMP daily limit reached")
        if "invalid api key" in text:
            raise AuthError("FMP rejected the API key")
        if any(w in text for w in ("restricted", "exclusive", "subscription", "upgrade")):
            raise PlanRestrictedError("FMP: your plan doesn't include this data")
        raise ProviderError("FMP returned an error")
    return body


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if isinstance(value, str) and value else None
    except ValueError:
        return None


def _ny(value: Any) -> datetime | None:
    """FMP timestamps like "2026-10-30 16:30:05" are New York local time."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=NEW_YORK).astimezone(UTC)
    except ValueError:
        return None


def _public_at(row: dict[str, Any]) -> datetime | None:
    accepted = _ny(row.get("acceptedDate"))
    if accepted is not None:
        return accepted
    filed = _day(row.get("filingDate"))
    if filed is None:
        return None
    return datetime.combine(filed, time(23, 59, 59), NEW_YORK).astimezone(UTC)  # as SEC parser


def statement_facts(
    rows: list[dict[str, Any]], items: dict[str, Item], *, instant: bool
) -> list[FundamentalFact]:
    out: list[FundamentalFact] = []
    for row in rows:
        end, filed_at = _day(row.get("date")), _public_at(row)
        period = str(row.get("period") or "")
        if end is None or filed_at is None or not period:
            continue
        kind = PeriodType.INSTANT if instant else (
            PeriodType.ANNUAL if period == "FY" else PeriodType.QUARTERLY)  # fmt: skip
        fiscal_year = row.get("fiscalYear") or row.get("calendarYear")
        for field, (concept, unit, sign) in items.items():
            value = _num(row.get(field))
            if value is None:
                continue
            out.append(
                FundamentalFact(
                    concept=concept,
                    value=abs(value) if sign < 0 else value,
                    unit=(row.get("reportedCurrency") or "USD") if unit == "USD" else unit,
                    period_type=kind,
                    period_end=end,
                    fiscal_year=int(fiscal_year) if fiscal_year else None,
                    fiscal_period=period,
                    filed_at=filed_at,
                    form="10-K" if period == "FY" else "10-Q",
                )
            )
    return out


def quote(body: list[dict[str, Any]]) -> Quote | None:
    row = body[0] if body else {}
    price, stamp = _num(row.get("price")), row.get("timestamp")
    if not price or not stamp or not row.get("symbol"):
        return None
    return Quote(
        symbol=row["symbol"],
        ts=datetime.fromtimestamp(stamp, UTC),
        last=price,
        open=_num(row.get("open")),
        high=_num(row.get("dayHigh")),
        low=_num(row.get("dayLow")),
        prev_close=_num(row.get("previousClose")),
        volume=_num(row.get("volume")),
    )


def bars(rows: list[dict[str, Any]], *, adjusted: bool) -> list[Bar]:
    keys = (
        ("adjOpen", "adjHigh", "adjLow", "adjClose")
        if adjusted
        else ("open", "high", "low", "close")
    )
    out = []
    for row in rows:
        day = _day(row.get("date"))
        o, h, lo, c = (_num(row.get(k)) for k in keys)
        if day is None or o is None or h is None or lo is None or c is None:
            continue
        out.append(
            Bar(ts=datetime.combine(day, time(), UTC), open=o, high=h, low=lo, close=c,
                volume=_num(row.get("volume")) or 0.0, adj_close=c if adjusted else None)
        )  # fmt: skip
    return sorted(out, key=lambda b: b.ts)  # FMP returns newest first


def profile(rows: list[dict[str, Any]]) -> Profile | None:
    row = rows[0] if rows else {}
    if not row.get("symbol") or not row.get("companyName"):
        return None
    employees = row.get("fullTimeEmployees")
    return Profile(
        symbol=row["symbol"],
        name=row["companyName"],
        cik=row.get("cik") or None,
        exchange=row.get("exchange") or None,
        country=row.get("country") or None,
        currency=row.get("currency") or None,
        sector=row.get("sector") or None,
        industry=row.get("industry") or None,
        description=row.get("description") or None,
        website=row.get("website") or None,
        employees=int(str(employees)) if str(employees or "").isdigit() else None,
        ipo_date=_day(row.get("ipoDate")),
    )


def search(rows: list[dict[str, Any]], limit: int) -> list[SecurityRef]:
    out = []
    for row in rows:
        if row.get("exchange") not in US_EXCHANGES or not row.get("symbol"):
            continue
        out.append(SecurityRef(symbol=row["symbol"], name=row.get("name") or row["symbol"],
                               exchange=row["exchange"]))  # fmt: skip
        if len(out) >= limit:
            break
    return out


def news(rows: list[dict[str, Any]]) -> list[NewsItem]:
    out = []
    for row in rows:
        published, url, title = _ny(row.get("publishedDate")), row.get("url"), row.get("title")
        if not (published and url and title):
            continue
        out.append(
            NewsItem(
                id=f"fmp:{url}",
                title=title,
                url=url,
                published_at=published,
                source=row.get("publisher") or row.get("site") or None,
                summary=row.get("text") or None,
                symbols=[row["symbol"]] if row.get("symbol") else [],
            )
        )
    return out


def earnings(rows: list[dict[str, Any]]) -> list[EarningsEvent]:
    return [
        EarningsEvent(symbol=row["symbol"], report_date=day,
                      eps_estimate=_num(row.get("epsEstimated")))
        for row in rows
        if row.get("symbol") and (day := _day(row.get("date"))) is not None
    ]  # fmt: skip


def estimates(rows: list[dict[str, Any]], as_of: date) -> list[EstimateConsensus]:
    metrics: tuple[tuple[Literal["eps", "revenue", "ebitda"], str, str, str, str], ...] = (
        ("eps", "epsAvg", "epsHigh", "epsLow", "numAnalystsEps"),
        ("revenue", "revenueAvg", "revenueHigh", "revenueLow", "numAnalystsRevenue"),
        ("ebitda", "ebitdaAvg", "ebitdaHigh", "ebitdaLow", "numAnalystsRevenue"),
    )
    out = []
    for row in rows:
        end = _day(row.get("date"))
        if end is None:
            continue
        for metric, avg, hi, lo, n in metrics:
            if _num(row.get(avg)) is None:
                continue
            analysts = row.get(n)
            out.append(
                EstimateConsensus(
                    fiscal_period_end=end,
                    period_type=PeriodType.ANNUAL,
                    metric=metric,
                    mean=_num(row.get(avg)),
                    high=_num(row.get(hi)),
                    low=_num(row.get(lo)),
                    analysts=int(analysts) if isinstance(analysts, int) else None,
                    as_of=as_of,
                )
            )
    return out


def splits(rows: list[dict[str, Any]]) -> list[Split]:
    out = [
        Split(ex_date=day, numerator=n, denominator=d)
        for row in rows
        if (day := _day(row.get("date"))) is not None
        and (n := _num(row.get("numerator")))
        and (d := _num(row.get("denominator")))
    ]
    return sorted(out, key=lambda s: s.ex_date)


def dividends(rows: list[dict[str, Any]]) -> list[Dividend]:
    out = [
        Dividend(ex_date=day, amount=amount, pay_date=_day(row.get("paymentDate")),
                 record_date=_day(row.get("recordDate")))
        for row in rows
        if (day := _day(row.get("date"))) is not None
        and (amount := _num(row.get("dividend"))) is not None
    ]  # fmt: skip
    return sorted(out, key=lambda d: d.ex_date)
