# SPDX-License-Identifier: AGPL-3.0-or-later
"""Factor engine (methodology §2): compute sub-metrics, cross-sectionally normalize, and
write to `factor_score`.  Each composite degrades gracefully: it uses whatever sub-metrics
have data for a given issuer/date and shows null when none are available.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from cerno.fundamentals.concept_map import Statement, concept_map
from cerno.fundamentals.store import View, shares_history, statement_table
from cerno.quant.registry import Metric, Unit, register
from cerno.quant.stats import beta, weekly_returns
from cerno.storage.duck import DuckDB

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Metric registry
# ---------------------------------------------------------------------------

# --- Momentum ---------------------------------------------------------------
MOM_12_1 = register(
    Metric(
        "momentum_12_1",
        1,
        "12-1M Momentum",
        Unit.FRACTION,
        "Total return from t-252 to t-21 trading days (skips most recent month).",
        "Price appreciation over the past year, skipping the most recent month to avoid reversal.",
        "cerno.quant.factors.MOM_12_1",
    )
)
MOM_6_1 = register(
    Metric(
        "momentum_6_1",
        1,
        "6-1M Momentum",
        Unit.FRACTION,
        "Total return from t-126 to t-21 trading days.",
        "Price appreciation over the past six months, excluding the most recent month.",
        "cerno.quant.factors.MOM_6_1",
    )
)
MOM_HI52W = register(
    Metric(
        "momentum_hi52w",
        1,
        "52W-High Proximity",
        Unit.FRACTION,
        "Current price divided by its 52-week high.  Values near 1 indicate strength.",
        "How close the current price is to its 52-week peak; near 1.0 signals relative strength.",
        "cerno.quant.factors.MOM_HI52W",
    )
)

# --- Low Volatility ---------------------------------------------------------
LVOL_RVOL = register(
    Metric(
        "low_vol_rvol",
        1,
        "Realised Volatility (252d)",
        Unit.FRACTION,
        "Annualised standard deviation of daily log-returns over 252 trading days.",
        "Annualised daily return volatility over the past year;"
        " lower scores higher on this factor.",
        "cerno.quant.factors.LVOL_RVOL",
    )
)
LVOL_BETA = register(
    Metric(
        "low_vol_beta",
        1,
        "Beta (2Y weekly, Vasicek)",
        Unit.NUMBER,
        "Vasicek-shrunk OLS beta vs SPY using 2 years of weekly returns.",
        "Market sensitivity shrunk toward 1 (Vasicek); lower values score higher on this factor.",
        "cerno.quant.factors.LVOL_BETA",
    )
)

# --- Size -------------------------------------------------------------------
SIZE_MKT_CAP = register(
    Metric(
        "size_mkt_cap",
        1,
        "Market Cap",
        Unit.USD,
        "Shares outstanding × latest price.",
        "Total market value of outstanding shares;"
        " smaller companies score higher on the size factor.",
        "cerno.quant.factors.SIZE_MKT_CAP",
    )
)

# --- Value ------------------------------------------------------------------
VAL_EY = register(
    Metric(
        "value_ey",
        1,
        "Earnings Yield",
        Unit.FRACTION,
        "EBIT (TTM) / Enterprise Value.  EV = market cap + net debt.",
        "Operating earnings as a share of enterprise value; higher means cheaper.",
        "cerno.quant.factors.VAL_EY",
    )
)
VAL_FCF_YIELD = register(
    Metric(
        "value_fcf_yield",
        1,
        "FCF Yield",
        Unit.FRACTION,
        "(CFO - CapEx) TTM / Market cap.",
        "Free cash flow as a share of market cap; higher means more cash per dollar of price.",
        "cerno.quant.factors.VAL_FCF_YIELD",
    )
)
VAL_BP = register(
    Metric(
        "value_bp",
        1,
        "Book-to-Price",
        Unit.RATIO,
        "Total shareholders' equity (latest quarter) / Market cap.",
        "Book value per dollar of market cap; higher may indicate undervaluation.",
        "cerno.quant.factors.VAL_BP",
    )
)
VAL_SALES_EV = register(
    Metric(
        "value_sales_ev",
        1,
        "Sales-to-EV",
        Unit.RATIO,
        "Revenue (TTM) / Enterprise Value.",
        "Annual sales per dollar of enterprise value; higher values indicate cheaper valuation.",
        "cerno.quant.factors.VAL_SALES_EV",
    )
)

# --- Quality ----------------------------------------------------------------
QUAL_GP_ASSETS = register(
    Metric(
        "quality_gp_assets",
        1,
        "Gross Profitability",
        Unit.FRACTION,
        "Gross profit (TTM) / Total assets — Novy-Marx (2013).",
        "Gross profit scaled by assets; a proven predictor of future returns (Novy-Marx 2013).",
        "cerno.quant.factors.QUAL_GP_ASSETS",
    )
)
QUAL_ACCRUALS = register(
    Metric(
        "quality_accruals",
        1,
        "Accruals (-)",
        Unit.FRACTION,
        "-(Net income - CFO) TTM / average total assets.  Higher = more cash-based earnings.",
        "Cash earnings quality;"
        " higher values indicate profits backed by cash rather than accruals.",
        "cerno.quant.factors.QUAL_ACCRUALS",
    )
)
QUAL_LEVERAGE = register(
    Metric(
        "quality_leverage",
        1,
        "Leverage (-)",
        Unit.RATIO,
        "-Net debt / EBITDA TTM.  Higher = less leveraged.",
        "Financial risk measure; higher means the company carries less debt relative to earnings.",
        "cerno.quant.factors.QUAL_LEVERAGE",
    )
)

# --- Growth -----------------------------------------------------------------
GROW_REV_YOY = register(
    Metric(
        "growth_rev_yoy",
        1,
        "Revenue Growth YoY",
        Unit.FRACTION,
        "TTM revenue now vs TTM revenue one year ago.",
        "Year-over-year top-line growth on a trailing twelve-month basis.",
        "cerno.quant.factors.GROW_REV_YOY",
    )
)
GROW_EPS_YOY = register(
    Metric(
        "growth_eps_yoy",
        1,
        "EPS Growth YoY",
        Unit.FRACTION,
        "Diluted EPS (TTM) now vs one year ago.",
        "Year-over-year diluted earnings-per-share growth on a trailing twelve-month basis.",
        "cerno.quant.factors.GROW_EPS_YOY",
    )
)

# --- Composites -------------------------------------------------------------
FACTOR_MOMENTUM = register(
    Metric(
        "momentum",
        1,
        "Momentum",
        Unit.FRACTION,
        "Mean z-score of 12-1M, 6-1M returns and 52W-high proximity, re-normalised.",
        "Equal-weighted composite of three momentum signals, cross-sectionally normalised.",
        "cerno.quant.factors.factor_momentum",
    )
)
FACTOR_LOW_VOL = register(
    Metric(
        "low_vol",
        1,
        "Low Volatility",
        Unit.FRACTION,
        "Mean z-score of -realised vol and -beta, re-normalised.",
        "Composite of negated realised volatility and beta; higher means calmer price behaviour.",
        "cerno.quant.factors.factor_low_vol",
    )
)
FACTOR_SIZE = register(
    Metric(
        "size",
        1,
        "Size",
        Unit.FRACTION,
        "-log(market cap), normalised.  Smaller companies score higher.",
        "Inverse-size signal; smaller companies historically earn a premium over larger ones.",
        "cerno.quant.factors.factor_size",
    )
)
FACTOR_VALUE = register(
    Metric(
        "value",
        1,
        "Value",
        Unit.FRACTION,
        "Mean z-score of earnings yield, FCF yield, book-to-price and sales-to-EV.",
        "Equal-weighted composite of four valuation ratios;"
        " higher means cheaper relative to peers.",
        "cerno.quant.factors.factor_value",
    )
)
FACTOR_QUALITY = register(
    Metric(
        "quality",
        1,
        "Quality",
        Unit.FRACTION,
        "Mean z-score of gross profitability, accruals (-) and leverage (-).",
        "Equal-weighted composite of profitability, earnings quality and balance-sheet strength.",
        "cerno.quant.factors.factor_quality",
    )
)
FACTOR_GROWTH = register(
    Metric(
        "growth",
        1,
        "Growth",
        Unit.FRACTION,
        "Mean z-score of revenue YoY and EPS YoY growth.",
        "Equal-weighted composite of revenue and EPS growth rates.",
        "cerno.quant.factors.factor_growth",
    )
)
CERNO_SCORE = register(
    Metric(
        "cerno_score",
        1,
        "Cerno Score",
        Unit.NUMBER,
        "Composite 0-100: Quality 0.25, Value 0.20, Momentum 0.20, Growth 0.10; "
        "descriptive only, not a recommendation.",
        "Overall quality-tilted composite score scaled 0-100;"
        " descriptive only, not a recommendation.",
        "cerno.quant.factors.cerno_score",
    )
)

# Composite factor sub-metric lists
_COMPOSITE_SUBS: dict[str, list[str]] = {
    "momentum": ["momentum_12_1", "momentum_6_1", "momentum_hi52w"],
    "low_vol": ["low_vol_rvol", "low_vol_beta"],
    "size": ["size_mkt_cap"],
    "value": ["value_ey", "value_fcf_yield", "value_bp", "value_sales_ev"],
    "quality": ["quality_gp_assets", "quality_accruals", "quality_leverage"],
    "growth": ["growth_rev_yoy", "growth_eps_yoy"],
}
# Default Cerno Score weights (methodology §2 — Cerno Score)
_SCORE_WEIGHTS: dict[str, float] = {
    "quality": 0.25,
    "value": 0.20,
    "momentum": 0.20,
    "growth": 0.10,
}
# Factors where higher raw value is *worse* (negated before scoring)
_NEGATE: frozenset[str] = frozenset({"low_vol_rvol", "low_vol_beta", "size_mkt_cap"})


# ---------------------------------------------------------------------------
# Cross-sectional statistics (methodology §1)
# ---------------------------------------------------------------------------


def _winsorise(values: list[float]) -> list[float]:
    """Clip at 1st / 99th percentile."""
    n = len(values)
    if n < 4:
        return values
    s = sorted(values)
    lo, hi = s[max(0, int(0.01 * n))], s[min(n - 1, int(0.99 * n))]
    return [max(lo, min(hi, v)) for v in values]


def robust_zscore(raw: list[float | None]) -> list[float | None]:
    """Robust z-score (methodology §1): winsorise, then (x-median)/(1.4826*MAD), clip ±3."""
    idx = [i for i, v in enumerate(raw) if v is not None and math.isfinite(v)]
    if len(idx) < 4:
        return [None] * len(raw)
    vals: list[float] = [v for v in (raw[i] for i in idx) if v is not None]
    vals = _winsorise(vals)
    med = sorted(vals)[len(vals) // 2]
    mad = sorted(abs(v - med) for v in vals)[len(vals) // 2]
    scale = 1.4826 * mad
    out: list[float | None] = [None] * len(raw)
    for pos, i in enumerate(idx):
        if scale == 0:
            # MAD=0 means most values equal the median; clip anything that differs.
            z = 0.0 if vals[pos] == med else (3.0 if vals[pos] > med else -3.0)
        else:
            z = (vals[pos] - med) / scale
        out[i] = max(-3.0, min(3.0, z))
    return out


def percentile_rank(raw: list[float | None]) -> list[float | None]:
    """Rank within non-null observations → [0, 1]."""
    pairs = [(i, v) for i, v in enumerate(raw) if v is not None and math.isfinite(v)]
    if not pairs:
        return [None] * len(raw)
    ordered = sorted(pairs, key=lambda x: x[1])
    n = len(ordered)
    out: list[float | None] = [None] * len(raw)
    for rank, (i, _) in enumerate(ordered):
        out[i] = rank / max(n - 1, 1)
    return out


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

_SPY_ID = "spy"  # issuer_id used for the SPY benchmark in the security table


def _trade_dates(duck: DuckDB, as_of: date, lookback: int = 270) -> list[date]:
    """Sorted list of trading dates within [as_of - lookback_days, as_of]."""
    since = as_of - timedelta(days=lookback)
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT DISTINCT date FROM bar_1d WHERE date >= ? AND date <= ? ORDER BY date",
            [since, as_of],
        ).fetchall()
    return [r[0] for r in rows]


def _nth_trading_date(dates: list[date], n: int) -> date | None:
    """Return the trading date that is n sessions before the last one (0-indexed from end)."""
    if n >= len(dates):
        return None
    return dates[-(n + 1)]


def _price_map(duck: DuckDB, as_of: date) -> dict[str, dict[str, float]]:
    """Return {security_id: {date_iso: close}} for all bars in the past year."""
    since = as_of - timedelta(days=370)
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT security_id, date, c FROM bar_1d WHERE date >= ? AND date <= ?",
            [since, as_of],
        ).fetchall()
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        sid, d, c = str(r[0]), r[1], float(r[2])
        if sid not in out:
            out[sid] = {}
        out[sid][d.isoformat()] = c
    return out


def _security_issuer(duck: DuckDB) -> dict[str, str]:
    """Return {security_id: issuer_id}."""
    with duck.cursor() as cur:
        rows = cur.execute("SELECT id, issuer_id FROM security").fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


def _issuer_primary_security(duck: DuckDB) -> dict[str, str]:
    """Return {issuer_id: security_id} — highest ADV security per issuer."""
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT s.issuer_id, s.id FROM security s "
            "JOIN (SELECT security_id, AVG(v) AS adv FROM bar_1d GROUP BY security_id) a "
            "ON a.security_id = s.id "
            "QUALIFY ROW_NUMBER() OVER (PARTITION BY s.issuer_id ORDER BY a.adv DESC) = 1"
        ).fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


def _mkt_cap(duck: DuckDB, as_of: date) -> dict[str, float | None]:
    """Return {issuer_id: market_cap_usd} using latest price × most recent shares."""
    issuer_sec = _issuer_primary_security(duck)
    prices: dict[str, float] = {}
    if issuer_sec:
        with duck.cursor() as cur:
            rows = cur.execute(
                "SELECT security_id, c FROM bar_1d "
                "WHERE date = (SELECT MAX(date) FROM bar_1d WHERE date <= ?) "
                "AND security_id = ANY(?)",
                [as_of, list(issuer_sec.values())],
            ).fetchall()
        prices = {str(r[0]): float(r[1]) for r in rows}

    out: dict[str, float | None] = {}
    for issuer_id, sec_id in issuer_sec.items():
        price = prices.get(sec_id)
        if price is None:
            out[issuer_id] = None
            continue
        # Latest shares outstanding known at as_of
        as_of_dt = datetime(as_of.year, as_of.month, as_of.day, 23, 59, 59, tzinfo=UTC)
        hist = shares_history(duck, issuer_id, as_of_dt)
        shares = next((s for d, s in reversed(hist) if d <= as_of), None)
        out[issuer_id] = price * shares if shares else None
    return out


# ---------------------------------------------------------------------------
# Sub-metric computation
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class SubMetric:
    id: str
    value: float | None
    z: float | None = None
    pct_universe: float | None = None
    pct_industry: float | None = None


@dataclass(slots=True)
class FactorRow:
    issuer_id: str
    sub_metrics: list[SubMetric] = field(default_factory=list)
    composite_z: float | None = None
    composite_pct: float | None = None


def _momentum_rows(
    price_map: dict[str, dict[str, float]],
    sec_issuer: dict[str, str],
    trade_dates: list[date],
) -> dict[str, dict[str, float | None]]:
    """Compute momentum sub-metrics per issuer. Returns {issuer_id: {metric_id: value}}."""
    d_now = _nth_trading_date(trade_dates, 0)
    d_21 = _nth_trading_date(trade_dates, 21)
    d_126 = _nth_trading_date(trade_dates, 126)
    d_252 = _nth_trading_date(trade_dates, 252)
    if d_now is None or d_21 is None:
        return {}

    out: dict[str, dict[str, float | None]] = {}
    # For each security, then fold to issuer (take security with most data)
    issuer_best: dict[str, int] = {}
    for sec_id, prices in price_map.items():
        issuer_id = sec_issuer.get(sec_id)
        if issuer_id is None:
            continue
        p_now = prices.get(d_now.isoformat())
        p_21 = prices.get(d_21.isoformat()) if d_21 else None
        p_126 = prices.get(d_126.isoformat()) if d_126 else None
        p_252 = prices.get(d_252.isoformat()) if d_252 else None

        if p_now is None or p_21 is None:
            continue

        m12_1 = (p_21 / p_252 - 1) if p_252 and p_252 > 0 else None
        m6_1 = (p_21 / p_126 - 1) if p_126 and p_126 > 0 else None
        # 52W high over last 252 trading sessions from p_now's perspective
        hi52w_prices = [
            v
            for d_iso, v in prices.items()
            if d_252 and d_iso >= d_252.isoformat() and d_iso <= d_now.isoformat()
        ]
        hi52w = p_now / max(hi52w_prices) if hi52w_prices and max(hi52w_prices) > 0 else None

        # Prefer security with more non-null metrics
        present = sum(1 for x in [m12_1, m6_1, hi52w] if x is not None)
        if issuer_id not in issuer_best or present > issuer_best[issuer_id]:
            issuer_best[issuer_id] = present
            out[issuer_id] = {
                "momentum_12_1": m12_1,
                "momentum_6_1": m6_1,
                "momentum_hi52w": hi52w,
            }
    return out


def _low_vol_rows(
    price_map: dict[str, dict[str, float]],
    sec_issuer: dict[str, str],
    trade_dates: list[date],
) -> dict[str, dict[str, float | None]]:
    """Return {issuer_id: {metric_id: value}} for low-vol sub-metrics."""
    # 252d realised vol
    if not trade_dates:
        return {}
    vol_window = set(trade_dates[-253:]) if len(trade_dates) >= 253 else set(trade_dates)

    # SPY security_id for beta
    spy_prices: dict[date, float] | None = None
    for sec_id, issuer_id in sec_issuer.items():
        if issuer_id.lower() == _SPY_ID:
            spy_data = price_map.get(sec_id, {})
            spy_prices = {date.fromisoformat(k): v for k, v in spy_data.items()}
            break

    out: dict[str, dict[str, float | None]] = {}
    issuer_best: dict[str, int] = {}
    for sec_id, prices in price_map.items():
        lvol_iid: str | None = sec_issuer.get(sec_id)
        if lvol_iid is None:
            continue
        # Daily returns for vol
        sorted_dates = sorted(prices.keys())
        log_rets: list[float] = []
        for i in range(1, len(sorted_dates)):
            d1, d0 = sorted_dates[i], sorted_dates[i - 1]
            if d0 not in [d.isoformat() for d in vol_window]:
                continue
            p1, p0 = prices[d1], prices[d0]
            if p0 > 0 and p1 > 0:
                log_rets.append(math.log(p1 / p0))
        rvol = None
        if len(log_rets) >= 60:
            mean = sum(log_rets) / len(log_rets)
            var = sum((r - mean) ** 2 for r in log_rets) / (len(log_rets) - 1)
            rvol = math.sqrt(var * 252)

        # Beta vs SPY (Vasicek-shrunk)
        b = None
        if spy_prices:
            stock_weekly = weekly_returns(
                [date.fromisoformat(k) for k in sorted(prices)],
                [prices[k] for k in sorted(prices)],
            )
            b = beta(stock_weekly, spy_prices)

        present = sum(1 for x in [rvol, b] if x is not None)
        if lvol_iid not in issuer_best or present > issuer_best[lvol_iid]:
            issuer_best[lvol_iid] = present
            out[lvol_iid] = {
                "low_vol_rvol": rvol,  # higher = worse; negated during scoring
                "low_vol_beta": b,  # higher = worse; negated during scoring
            }
    return out


def _get_latest(tbl: Any, item_id: str) -> float | None:
    cells = tbl.rows.get(item_id, [])
    for c in cells:
        if c is not None:
            return float(c.value)
    return None


def _get_yr_ago(
    duck: DuckDB,
    issuer_id: str,
    cmap: Any,
    year_ago_dt: datetime,
    item_id: str,
) -> float | None:
    try:
        tbl_yr = statement_table(
            duck, issuer_id, cmap, Statement.INCOME, View.TTM, year_ago_dt, limit=4
        )
        cells = tbl_yr.rows.get(item_id, [])
        for c in cells:
            if c is not None:
                return c.value
    except Exception:
        log.debug("Could not fetch year-ago fundamentals for %s/%s", issuer_id, item_id)
    return None


def _fundamentals_rows(
    duck: DuckDB, issuer_ids: list[str], as_of: date
) -> dict[str, dict[str, float | None]]:
    """Compute value, quality, and growth sub-metrics from fundamentals."""
    cmap = concept_map()
    as_of_dt = datetime(as_of.year, as_of.month, as_of.day, 23, 59, 59, tzinfo=UTC)
    year_ago_dt = datetime(as_of.year - 1, as_of.month, as_of.day, 23, 59, 59, tzinfo=UTC)
    out: dict[str, dict[str, float | None]] = {}

    for issuer_id in issuer_ids:
        try:
            ttm_tbl = statement_table(
                duck, issuer_id, cmap, Statement.INCOME, View.TTM, as_of_dt, limit=4
            )
            bs_tbl = statement_table(
                duck, issuer_id, cmap, Statement.BALANCE, View.QUARTERLY, as_of_dt, limit=2
            )
            cf_tbl = statement_table(
                duck, issuer_id, cmap, Statement.CASH_FLOW, View.TTM, as_of_dt, limit=4
            )
        except Exception:
            out[issuer_id] = {}
            continue

        revenue = _get_latest(ttm_tbl, "revenue")
        gross_profit = _get_latest(ttm_tbl, "gross_profit")
        ebit = _get_latest(ttm_tbl, "operating_income")
        net_income = _get_latest(ttm_tbl, "net_income")
        eps_diluted = _get_latest(ttm_tbl, "eps_diluted")

        total_assets = _get_latest(bs_tbl, "total_assets")
        total_equity = _get_latest(bs_tbl, "total_equity")
        cash = _get_latest(bs_tbl, "cash")
        st_debt = _get_latest(bs_tbl, "short_term_debt")
        lt_debt = _get_latest(bs_tbl, "long_term_debt")
        da = _get_latest(cf_tbl, "depreciation_amortization")
        cfo = _get_latest(cf_tbl, "cfo")
        capex = _get_latest(cf_tbl, "capex")

        # Derived: net debt, EV, EBITDA
        gross_debt = (st_debt or 0.0) + (lt_debt or 0.0)
        net_debt = gross_debt - (cash or 0.0)

        # --- Value sub-metrics (require market cap from caller) ---
        # We store the fundamental parts here; the caller combines with market cap.
        ebitda = None
        if ebit is not None and da is not None:
            ebitda = ebit + da

        # --- Quality ---
        gp_assets = None
        if gross_profit is not None and total_assets and total_assets > 0:
            gp_assets = gross_profit / total_assets

        accruals = None
        if net_income is not None and cfo is not None and total_assets and total_assets > 0:
            accruals = -(net_income - cfo) / total_assets

        leverage = None
        if ebitda and ebitda != 0:
            leverage = -(net_debt / ebitda)

        # --- Growth ---
        rev_yoy = None
        if revenue is not None:
            rev_yr_ago = _get_yr_ago(duck, issuer_id, cmap, year_ago_dt, "revenue")
            if rev_yr_ago and rev_yr_ago != 0:
                rev_yoy = (revenue - rev_yr_ago) / abs(rev_yr_ago)

        eps_yoy = None
        if eps_diluted is not None:
            eps_yr_ago = _get_yr_ago(duck, issuer_id, cmap, year_ago_dt, "eps_diluted")
            if eps_yr_ago and eps_yr_ago != 0:
                eps_yoy = (eps_diluted - eps_yr_ago) / abs(eps_yr_ago)

        out[issuer_id] = {
            # Fundamental parts for Value (needs market cap below)
            "_revenue_ttm": revenue,
            "_ebit_ttm": ebit,
            "_fcf_ttm": (cfo - capex) if cfo is not None and capex is not None else None,
            "_equity": total_equity,
            "_net_debt": net_debt,
            "_ebitda": ebitda,
            # Quality
            "quality_gp_assets": gp_assets,
            "quality_accruals": accruals,
            "quality_leverage": leverage,
            # Growth
            "growth_rev_yoy": rev_yoy,
            "growth_eps_yoy": eps_yoy,
        }
    return out


# ---------------------------------------------------------------------------
# Main computation entry point
# ---------------------------------------------------------------------------


def compute_factors(duck: DuckDB, as_of: date | None = None, *, price_only: bool = False) -> int:
    """Compute all factor scores for every issuer with data, write to `factor_score`.

    When ``price_only=True``, fundamentals queries are skipped (momentum, low-vol,
    size only).  Used during historical backfill where we lack point-in-time
    fundamentals data and the per-issuer queries would be prohibitively slow.

    Returns the number of rows written.
    """
    if as_of is None:
        as_of = datetime.now(UTC).date()

    trade_dates = _trade_dates(duck, as_of)
    if not trade_dates:
        log.debug("No trading data found for %s, skipping factor computation", as_of)
        return 0

    log.info("Computing factor scores as of %s (%d trading dates loaded)", as_of, len(trade_dates))

    # --- Price-based data ---
    price_map = _price_map(duck, as_of)
    sec_issuer = _security_issuer(duck)
    mkt_caps = _mkt_cap(duck, as_of)

    if not price_map:
        log.debug("No price data, skipping factor computation")
        return 0

    mom_data = _momentum_rows(price_map, sec_issuer, trade_dates)
    lvol_data = _low_vol_rows(price_map, sec_issuer, trade_dates)

    # --- Fundamentals-based data (skipped in price_only / backfill mode) ---
    all_issuer_ids = list(set(mkt_caps) | set(mom_data) | set(lvol_data))
    fund_data: dict[str, dict[str, float | None]] = (
        {} if price_only else _fundamentals_rows(duck, all_issuer_ids, as_of)
    )

    # Combine into per-issuer raw sub-metric dicts, adding Value metrics via market cap
    raw_all: dict[str, dict[str, float | None]] = {}
    for issuer_id in all_issuer_ids:
        d: dict[str, float | None] = {}
        d.update(mom_data.get(issuer_id, {}))
        d.update(lvol_data.get(issuer_id, {}))

        fd = fund_data.get(issuer_id, {})
        # Pull out internal keys needed for value computation
        revenue_ttm = fd.get("_revenue_ttm")
        ebit_ttm = fd.get("_ebit_ttm")
        fcf_ttm = fd.get("_fcf_ttm")
        equity = fd.get("_equity")
        net_debt = fd.get("_net_debt")

        mkt_cap = mkt_caps.get(issuer_id)
        ev = (mkt_cap + net_debt) if (mkt_cap and net_debt is not None) else None

        d["value_ey"] = (ebit_ttm / ev) if ebit_ttm is not None and ev and ev > 0 else None
        d["value_fcf_yield"] = (
            (fcf_ttm / mkt_cap) if fcf_ttm is not None and mkt_cap and mkt_cap > 0 else None
        )
        d["value_bp"] = (
            (equity / mkt_cap) if equity is not None and mkt_cap and mkt_cap > 0 else None
        )
        d["value_sales_ev"] = (
            (revenue_ttm / ev) if revenue_ttm is not None and ev and ev > 0 else None
        )

        # Quality and Growth from fundamentals
        for k in [
            "quality_gp_assets",
            "quality_accruals",
            "quality_leverage",
            "growth_rev_yoy",
            "growth_eps_yoy",
        ]:
            d[k] = fd.get(k)

        # Size
        d["size_mkt_cap"] = mkt_cap

        raw_all[issuer_id] = d

    if not raw_all:
        return 0

    # --- Cross-sectional normalisation ---
    issuers = list(raw_all)
    sub_metric_ids = list({mid for d in raw_all.values() for mid in d})
    # Sort for determinism
    sub_metric_ids.sort()

    # z-score and percentile per sub-metric
    z_map: dict[str, dict[str, float | None]] = {iid: {} for iid in issuers}
    pct_map: dict[str, dict[str, float | None]] = {iid: {} for iid in issuers}

    for mid in sub_metric_ids:
        raws = [raw_all[iid].get(mid) for iid in issuers]
        # Negate "higher = worse" metrics before z-scoring
        if mid in _NEGATE:
            raws = [(-v if v is not None else None) for v in raws]
        zs = robust_zscore(raws)
        pcts = percentile_rank(raws)
        for i, iid in enumerate(issuers):
            z_map[iid][mid] = zs[i]
            pct_map[iid][mid] = pcts[i]

    # Composite z-scores: mean of available sub-metric z-scores, re-normalised
    composite_raw: dict[str, dict[str, float | None]] = {iid: {} for iid in issuers}
    for factor_id, subs in _COMPOSITE_SUBS.items():
        comp_raws = []
        for iid in issuers:
            sub_zs: list[float] = [z for mid in subs if (z := z_map[iid].get(mid)) is not None]
            comp_raws.append(sum(sub_zs) / len(sub_zs) if sub_zs else None)
        comp_zs = robust_zscore(comp_raws)
        comp_pcts = percentile_rank(comp_raws)
        for i, iid in enumerate(issuers):
            composite_raw[iid][factor_id] = comp_raws[i]
            z_map[iid][factor_id] = comp_zs[i]
            pct_map[iid][factor_id] = comp_pcts[i]

    # Cerno Score: Phi(sum w_f * z_f) scaled 0-100
    for iid in issuers:
        weighted_z = sum(
            w * (z_map[iid].get(f) or 0.0)
            for f, w in _SCORE_WEIGHTS.items()
            if z_map[iid].get(f) is not None
        )
        # Φ(x) scaled to [0, 100]
        raw_all[iid]["cerno_score"] = 50.0 + 50.0 * math.erf(weighted_z / math.sqrt(2))
        z_map[iid]["cerno_score"] = z_map[iid].get("momentum")  # re-use momentum z as placeholder
        pct_map[iid]["cerno_score"] = pct_map[iid].get("momentum")

    # --- Write to factor_score ---
    all_factors = sub_metric_ids + list(_COMPOSITE_SUBS) + ["cerno_score"]
    rows_to_write: list[tuple[object, ...]] = []
    for iid in issuers:
        for fid in all_factors:
            raw_val = raw_all[iid].get(fid)
            z_val = z_map[iid].get(fid)
            pct_val = pct_map[iid].get(fid)
            if raw_val is None and z_val is None:
                continue
            rows_to_write.append((iid, as_of, fid, raw_val, z_val, pct_val, pct_val))

    if not rows_to_write:
        return 0

    with duck.cursor() as cur:
        cur.execute(
            "DELETE FROM factor_score WHERE date = ?",
            [as_of],
        )
        cur.executemany(
            "INSERT INTO factor_score "
            "(issuer_id, date, factor, raw, z, pct_universe, pct_industry) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows_to_write,
        )

    log.info("Wrote %d factor_score rows for %s", len(rows_to_write), as_of)
    return len(rows_to_write)


# ---------------------------------------------------------------------------
# Read helpers (used by the API)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FactorScore:
    factor: str
    raw: float | None
    z: float | None
    pct_universe: float | None
    pct_industry: float | None


def latest_scores(duck: DuckDB, issuer_id: str) -> tuple[date | None, list[FactorScore]]:
    """Return (as_of, scores) for the most recent factor computation date."""
    with duck.cursor() as cur:
        latest = cur.execute(
            "SELECT MAX(date) FROM factor_score WHERE issuer_id = ?",
            [issuer_id],
        ).fetchone()
        if not latest or latest[0] is None:
            return None, []
        as_of: date = latest[0]
        rows = cur.execute(
            "SELECT factor, raw, z, pct_universe, pct_industry "
            "FROM factor_score WHERE issuer_id = ? AND date = ?",
            [issuer_id, as_of],
        ).fetchall()
    return as_of, [
        FactorScore(
            str(r[0]),
            float(r[1]) if r[1] is not None else None,
            float(r[2]) if r[2] is not None else None,
            float(r[3]) if r[3] is not None else None,
            float(r[4]) if r[4] is not None else None,
        )
        for r in rows
    ]
