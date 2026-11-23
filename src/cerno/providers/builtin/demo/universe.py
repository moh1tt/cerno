# SPDX-License-Identifier: AGPL-3.0-or-later
"""The 50 demo tickers (11 sectors) and the per-sector parameters of the price model.

Fundamentals for these real companies come from SEC (public domain). Prices are
synthetic: the parameters below only make them *look* realistic (vol, beta,
correlation, valuation level). They are not market data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SectorModel:
    name: str
    beta: float
    """Loading on the market factor."""
    sector_vol: float
    """Annualized vol of the sector factor."""
    idio_vol: float
    """Annualized idiosyncratic vol."""
    pe: float
    """Typical trailing P/E used to place the final synthetic price."""
    drift: float
    """Annual expected log return."""
    eps_growth: float
    """Annual EPS growth used for synthetic consensus estimates."""


SECTORS: dict[str, SectorModel] = {
    s.name: s
    for s in (
        SectorModel("Information Technology", 1.20, 0.14, 0.26, 30, 0.12, 0.12),
        SectorModel("Communication Services", 1.05, 0.12, 0.26, 22, 0.09, 0.10),
        SectorModel("Consumer Discretionary", 1.10, 0.12, 0.27, 25, 0.08, 0.09),
        SectorModel("Consumer Staples", 0.60, 0.08, 0.14, 22, 0.05, 0.05),
        SectorModel("Health Care", 0.75, 0.10, 0.20, 20, 0.07, 0.07),
        SectorModel("Financials", 1.05, 0.12, 0.17, 14, 0.08, 0.07),
        SectorModel("Industrials", 1.00, 0.10, 0.19, 20, 0.07, 0.07),
        SectorModel("Energy", 0.90, 0.22, 0.18, 12, 0.05, 0.03),
        SectorModel("Materials", 1.00, 0.14, 0.22, 18, 0.05, 0.05),
        SectorModel("Utilities", 0.50, 0.09, 0.12, 18, 0.04, 0.05),
        SectorModel("Real Estate", 0.85, 0.12, 0.18, 35, 0.05, 0.05),
    )
}


@dataclass(frozen=True, slots=True)
class DemoEtf:
    """An index ETF with simulated prices only (no company, filings or fundamentals): it
    keeps the top bar's index strip alive in demo mode."""

    symbol: str
    name: str
    model: SectorModel
    close: float
    """Final synthetic close (round numbers, not real prices)."""
    volume: float


ETFS: tuple[DemoEtf, ...] = (
    DemoEtf(
        "SPY",
        "SPDR S&P 500 ETF Trust",
        SectorModel("ETF SPY", 1.00, 0.00, 0.02, 0, 0.07, 0),
        650.0,
        70e6,
    ),
    DemoEtf(
        "QQQ",
        "Invesco QQQ Trust",
        SectorModel("ETF QQQ", 1.20, 0.06, 0.03, 0, 0.09, 0),
        580.0,
        45e6,
    ),
    DemoEtf(
        "IWM",
        "iShares Russell 2000 ETF",
        SectorModel("ETF IWM", 1.15, 0.08, 0.05, 0, 0.06, 0),
        230.0,
        30e6,
    ),
)
SECTORS.update({e.model.name: e.model for e in ETFS})

# symbol → (sector, industry). Open, descriptive industry names (not a vendor taxonomy).
TICKERS: dict[str, tuple[str, str]] = {
    "AAPL": ("Information Technology", "Consumer Electronics"),
    "MSFT": ("Information Technology", "Software"),
    "NVDA": ("Information Technology", "Semiconductors"),
    "AMD": ("Information Technology", "Semiconductors"),
    "AVGO": ("Information Technology", "Semiconductors"),
    "TSM": ("Information Technology", "Semiconductor Foundry"),
    "ASML": ("Information Technology", "Semiconductor Equipment"),
    "MU": ("Information Technology", "Memory Semiconductors"),
    "AMAT": ("Information Technology", "Semiconductor Equipment"),
    "GOOGL": ("Communication Services", "Internet Services"),
    "META": ("Communication Services", "Internet Services"),
    "NFLX": ("Communication Services", "Streaming Entertainment"),
    "DIS": ("Communication Services", "Media & Entertainment"),
    "AMZN": ("Consumer Discretionary", "E-commerce & Cloud"),
    "TSLA": ("Consumer Discretionary", "Electric Vehicles"),
    "HD": ("Consumer Discretionary", "Home Improvement Retail"),
    "NKE": ("Consumer Discretionary", "Footwear & Apparel"),
    "MCD": ("Consumer Discretionary", "Restaurants"),
    "PG": ("Consumer Staples", "Household Products"),
    "KO": ("Consumer Staples", "Beverages"),
    "WMT": ("Consumer Staples", "Mass Retail"),
    "COST": ("Consumer Staples", "Warehouse Clubs"),
    "UNH": ("Health Care", "Managed Care"),
    "JNJ": ("Health Care", "Pharmaceuticals & MedTech"),
    "LLY": ("Health Care", "Pharmaceuticals"),
    "PFE": ("Health Care", "Pharmaceuticals"),
    "MRK": ("Health Care", "Pharmaceuticals"),
    "JPM": ("Financials", "Diversified Banks"),
    "BAC": ("Financials", "Diversified Banks"),
    "GS": ("Financials", "Investment Banking"),
    "V": ("Financials", "Payment Networks"),
    "MA": ("Financials", "Payment Networks"),
    "CAT": ("Industrials", "Construction Machinery"),
    "BA": ("Industrials", "Aerospace"),
    "GE": ("Industrials", "Aerospace Engines"),
    "UPS": ("Industrials", "Logistics"),
    "HON": ("Industrials", "Industrial Conglomerates"),
    "XOM": ("Energy", "Integrated Oil & Gas"),
    "CVX": ("Energy", "Integrated Oil & Gas"),
    "COP": ("Energy", "Oil & Gas Exploration"),
    "SLB": ("Energy", "Oilfield Services"),
    "LIN": ("Materials", "Industrial Gases"),
    "FCX": ("Materials", "Copper Mining"),
    "NEM": ("Materials", "Gold Mining"),
    "NEE": ("Utilities", "Electric Utilities"),
    "DUK": ("Utilities", "Electric Utilities"),
    "SO": ("Utilities", "Electric Utilities"),
    "PLD": ("Real Estate", "Industrial REITs"),
    "AMT": ("Real Estate", "Tower REITs"),
    "EQIX": ("Real Estate", "Data Center REITs"),
}

# XBRL concepts kept in the demo set (the rest of company-facts is dropped to stay small).
# First match wins where alternatives exist (e.g. revenue tags differ between companies).
REVENUE_CONCEPTS = (
    "us-gaap:Revenues",
    "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
    "us-gaap:SalesRevenueNet",
    "us-gaap:RevenuesNetOfInterestExpense",
    "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax",
    "us-gaap:RegulatedAndUnregulatedOperatingRevenue",
    "us-gaap:ElectricUtilityRevenue",
    "ifrs-full:Revenue",
)
EPS_CONCEPTS = ("us-gaap:EarningsPerShareDiluted", "ifrs-full:DilutedEarningsPerShare")
FACT_CONCEPTS: tuple[str, ...] = (
    *REVENUE_CONCEPTS,
    *EPS_CONCEPTS,
    "us-gaap:EarningsPerShareBasic",
    "us-gaap:CostOfRevenue",
    "us-gaap:GrossProfit",
    "us-gaap:ResearchAndDevelopmentExpense",
    "us-gaap:SellingGeneralAndAdministrativeExpense",
    "us-gaap:OperatingIncomeLoss",
    "us-gaap:InterestExpense",
    "us-gaap:IncomeTaxExpenseBenefit",
    "us-gaap:NetIncomeLoss",
    "us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding",
    "us-gaap:DepreciationDepletionAndAmortization",
    "us-gaap:Assets",
    "us-gaap:AssetsCurrent",
    "us-gaap:Liabilities",
    "us-gaap:LiabilitiesCurrent",
    "us-gaap:StockholdersEquity",
    "us-gaap:CashAndCashEquivalentsAtCarryingValue",
    "us-gaap:LongTermDebtNoncurrent",
    "us-gaap:NetCashProvidedByUsedInOperatingActivities",
    "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment",
    "us-gaap:PaymentsOfDividends",
    "us-gaap:PaymentsForRepurchaseOfCommonStock",
    "ifrs-full:ProfitLoss",
    "ifrs-full:Assets",
    "ifrs-full:Equity",
    "ifrs-full:CashFlowsFromUsedInOperatingActivities",
)
