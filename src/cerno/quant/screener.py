# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screener engine (P2-05, SC-1..SC-6): wide screen table refresh, filter DSL, run."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from cerno.storage.duck import DuckDB

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Field catalog (SC-1)
# ---------------------------------------------------------------------------


class FieldCategory(StrEnum):
    PRICE = "price"
    VOLUME = "volume"
    TECHNICAL = "technical"
    FUNDAMENTAL = "fundamental"
    VALUATION = "valuation"
    FACTOR = "factor"
    SENTIMENT = "sentiment"
    META = "meta"


@dataclass(frozen=True, slots=True)
class FieldMeta:
    id: str
    label: str
    description: str
    category: FieldCategory
    unit: str  # "%" | "x" | "USD" | "" | "score"
    higher_is: str  # "better" | "worse" | "neutral"


def _f(fid: str, label: str, desc: str, cat: FieldCategory, unit: str, hi: str) -> FieldMeta:
    return FieldMeta(fid, label, desc, cat, unit, hi)


_P = FieldCategory.PRICE
_V = FieldCategory.VOLUME
_T = FieldCategory.TECHNICAL
_FU = FieldCategory.FUNDAMENTAL
_VA = FieldCategory.VALUATION
_FA = FieldCategory.FACTOR
_SE = FieldCategory.SENTIMENT
_ME = FieldCategory.META

FIELDS: dict[str, FieldMeta] = {
    f.id: f
    for f in [
        # --- Price / returns ---
        _f("price", "Price", "Latest close price (USD).", _P, "USD", "neutral"),
        _f("pct_chg_1d", "1D %", "1-day price return.", _P, "%", "neutral"),
        _f("pct_chg_1w", "1W %", "5-session price return.", _P, "%", "neutral"),
        _f("pct_chg_1m", "1M %", "21-session price return.", _P, "%", "neutral"),
        _f("pct_chg_3m", "3M %", "63-session price return.", _P, "%", "neutral"),
        _f("pct_chg_ytd", "YTD %", "Year-to-date price return.", _P, "%", "neutral"),
        _f("pct_chg_1y", "1Y %", "252-session price return.", _P, "%", "neutral"),
        # --- Volume ---
        _f("volume", "Volume", "Last session's traded volume.", _V, "", "neutral"),
        _f("avg_vol_20d", "Avg Vol 20D", "20-day average daily volume.", _V, "", "neutral"),
        _f("volume_ratio", "Vol Ratio", "Volume / 20-day average.", _V, "x", "neutral"),
        # --- Market cap ---
        _f("mkt_cap", "Market Cap", "Market capitalisation (USD).", _ME, "USD", "neutral"),
        # --- Technicals ---
        _f("rsi_14", "RSI 14", "14-period RSI (0-100).", _T, "", "neutral"),
        _f("beta", "Beta", "2-year weekly beta vs SPY.", _T, "", "neutral"),
        # --- Fundamentals ---
        _f("revenue_ttm", "Revenue TTM", "Trailing 12-month revenue (USD).", _FU, "USD", "better"),
        _f("gross_margin", "Gross Margin", "Gross profit / revenue (TTM).", _FU, "%", "better"),
        _f(
            "operating_margin",
            "Op. Margin",
            "Operating income / revenue (TTM).",
            _FU,
            "%",
            "better",
        ),
        _f("net_margin", "Net Margin", "Net income / revenue (TTM).", _FU, "%", "better"),
        _f("roe", "ROE", "Net income / total equity (TTM).", _FU, "%", "better"),
        _f("roa", "ROA", "Net income / total assets (TTM).", _FU, "%", "better"),
        _f("debt_equity", "Debt/Equity", "(Short + long-term debt) / equity.", _FU, "x", "worse"),
        _f("quick_ratio", "Quick Ratio", "(Current assets - inventory) / CL.", _FU, "x", "better"),
        # --- Valuation ---
        _f("pe_ttm", "P/E TTM", "Price / TTM EPS.", _VA, "x", "worse"),
        _f("ev_ebitda", "EV/EBITDA", "Enterprise value / EBITDA (TTM).", _VA, "x", "worse"),
        _f("ps_ttm", "P/S TTM", "Market cap / TTM revenue.", _VA, "x", "worse"),
        _f("pb", "P/B", "Market cap / book value.", _VA, "x", "worse"),
        _f("fcf_yield", "FCF Yield", "Free cash flow / market cap (TTM).", _VA, "%", "better"),
        _f("div_yield", "Div. Yield", "Dividends / market cap (TTM).", _VA, "%", "neutral"),
        # --- Factor percentiles ---
        _f("momentum_pct", "Momentum %ile", "Momentum factor percentile.", _FA, "score", "better"),
        _f(
            "low_vol_pct",
            "Low-Vol %ile",
            "Low-volatility factor percentile.",
            _FA,
            "score",
            "better",
        ),
        _f(
            "size_pct",
            "Size %ile",
            "Size factor percentile (small = high).",
            _FA,
            "score",
            "better",
        ),
        _f("value_pct", "Value %ile", "Value factor percentile.", _FA, "score", "better"),
        _f("quality_pct", "Quality %ile", "Quality factor percentile.", _FA, "score", "better"),
        _f("growth_pct", "Growth %ile", "Growth factor percentile.", _FA, "score", "better"),
        _f("cerno_score", "Cerno Score", "Composite 0-100 Cerno score.", _FA, "score", "better"),
        # --- Sentiment ---
        _f(
            "sentiment_score",
            "Sentiment",
            "News sentiment mean (-1..1, 30 days).",
            _SE,
            "",
            "better",
        ),
        _f("buzz_z", "Buzz Z", "News volume z-score vs 90-day mean.", _SE, "", "neutral"),
        _f("surprise_z", "Surprise Z", "Sentiment surprise z-score.", _SE, "", "better"),
    ]
}

# Fields allowed in filter expressions (exclude display-only meta fields like `name`)
_SAFE_FIELDS: frozenset[str] = frozenset(FIELDS)

# ---------------------------------------------------------------------------
# Filter DSL  (SC-2)
# ---------------------------------------------------------------------------

VALID_OPS: frozenset[str] = frozenset(["=", "!=", "<", ">", "<=", ">="])


@dataclass(slots=True)
class FilterChip:
    field: str
    op: str
    value: float

    def to_sql(self) -> tuple[str, float]:
        """Return (sql_fragment, param) where sql_fragment uses a ? placeholder."""
        col = self.field  # already validated in parse_query
        return f"{col} {self.op} ?", self.value

    def to_text(self) -> str:
        return f"{self.field} {self.op} {self.value}"


class ParseError(ValueError):
    pass


# Tokenizer ------------------------------------------------------------------

_TOK = re.compile(
    r"\s*(?:"
    r"(>=|<=|!=|[=<>])"  # operators (longest first)
    r"|([A-Za-z_][A-Za-z0-9_]*)"  # identifiers / keywords
    r"|(-?[0-9]+(?:\.[0-9]*)?)"  # numbers
    r"|\(()\)?"  # parens (not used but accepted)
    r")\s*",
    re.ASCII,
)


def _tokenize(text: str) -> list[tuple[str, str]]:
    """Return list of (kind, value): 'OP'|'IDENT'|'NUM'|'LPAREN'|'RPAREN'."""
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        m = _TOK.match(text, pos)
        if not m:
            raise ParseError(f"unexpected character at position {pos}: {text[pos]!r}")
        pos = m.end()
        op, ident, num = m.group(1), m.group(2), m.group(3)
        if op:
            tokens.append(("OP", op))
        elif ident:
            upper = ident.upper()
            if upper in ("AND", "OR"):
                tokens.append(("LOGIC", upper))
            else:
                tokens.append(("IDENT", ident.lower()))
        elif num:
            tokens.append(("NUM", num))
    return tokens


def parse_query(text: str) -> list[FilterChip]:
    """Parse a text filter expression into a flat list of FilterChips.

    Supports: ``field op value`` joined by AND (OR is converted to AND for
    chip representation — round-trip fidelity).  Example::

        quality_pct > 70 AND ev_ebitda < 15
    """
    text = text.strip()
    if not text:
        return []

    try:
        tokens = _tokenize(text)
    except ParseError:
        return []

    chips: list[FilterChip] = []
    i = 0
    while i < len(tokens):
        kind, val = tokens[i]
        # Skip logical connectors
        if kind == "LOGIC":
            i += 1
            continue
        # Expect: IDENT OP NUM
        if kind != "IDENT":
            i += 1
            continue
        field = val
        if field not in _SAFE_FIELDS:
            i += 1
            continue
        if i + 2 >= len(tokens):
            break
        op_kind, op_val = tokens[i + 1]
        num_kind, num_val = tokens[i + 2]
        if op_kind != "OP" or num_kind != "NUM":
            i += 1
            continue
        if op_val not in VALID_OPS:
            i += 1
            continue
        try:
            value = float(num_val)
        except ValueError:
            i += 1
            continue
        chips.append(FilterChip(field=field, op=op_val, value=value))
        i += 3
    return chips


def chips_to_query(chips: list[FilterChip]) -> str:
    """Serialize chips to a canonical text query."""
    return " AND ".join(c.to_text() for c in chips)


def chips_to_sql(chips: list[FilterChip]) -> tuple[str, list[float]]:
    """Compile chips to a DuckDB-safe WHERE clause (empty string if no chips)."""
    if not chips:
        return "", []
    parts: list[str] = []
    params: list[float] = []
    for chip in chips:
        frag, param = chip.to_sql()
        parts.append(frag)
        params.append(param)
    return " AND ".join(parts), params


# ---------------------------------------------------------------------------
# Universe selector (SC-3)
# ---------------------------------------------------------------------------


class Universe(StrEnum):
    ALL = "all"
    SP500 = "sp500"
    R1000 = "r1000"
    R2000 = "r2000"


def _universe_join(universe: str) -> tuple[str, list[Any]]:
    """Return (extra_join_sql, params) for the given universe filter."""
    u = universe.lower()
    if u in (Universe.SP500, Universe.R1000, Universe.R2000):
        join = (
            "INNER JOIN index_member im "
            "ON im.security_id = sr.security_id "
            "AND im.index_id = ? "
            "AND im.valid_to IS NULL"
        )
        return join, [u]
    # sector filter: passed as "sector:technology" etc.
    if u.startswith("sector:"):
        return "WHERE sr.sector = ?", [u[7:]]
    return "", []


# ---------------------------------------------------------------------------
# Screen table refresh (SC-6)
# ---------------------------------------------------------------------------

_PRICE_BACK = {
    "pct_chg_1d": 1,
    "pct_chg_1w": 5,
    "pct_chg_1m": 21,
    "pct_chg_3m": 63,
    "pct_chg_1y": 252,
}

_BUILD_SQL = """
INSERT OR REPLACE INTO screen_row
WITH
-- Latest close per security
latest_bar AS (
    SELECT
        b.security_id,
        b.date,
        b.c AS price,
        b.v AS volume
    FROM bar_1d b
    WHERE b.date = (
        SELECT MAX(b2.date) FROM bar_1d b2 WHERE b2.security_id = b.security_id
    )
    AND b.c IS NOT NULL
),
-- Average volume over last 20 sessions
avg_vol AS (
    SELECT
        security_id,
        AVG(v) AS avg_vol_20d
    FROM (
        SELECT security_id, v,
               ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
        FROM bar_1d
        WHERE v IS NOT NULL
    ) t
    WHERE rn <= 20
    GROUP BY security_id
),
-- N-session-back prices for returns
back_prices AS (
    SELECT
        b.security_id,
        MAX(CASE WHEN rn = 2  THEN b.c END) AS p_1d,
        MAX(CASE WHEN rn = 6  THEN b.c END) AS p_1w,
        MAX(CASE WHEN rn = 22 THEN b.c END) AS p_1m,
        MAX(CASE WHEN rn = 64 THEN b.c END) AS p_3m,
        MAX(CASE WHEN rn = 253 THEN b.c END) AS p_1y
    FROM (
        SELECT security_id, c,
               ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
        FROM bar_1d
        WHERE c IS NOT NULL
    ) b
    WHERE rn BETWEEN 2 AND 253
    GROUP BY b.security_id
),
-- YTD price from first bar of current year
ytd_prices AS (
    SELECT
        security_id,
        c AS p_ytd
    FROM (
        SELECT security_id, c, date,
               ROW_NUMBER() OVER (
                   PARTITION BY security_id
                   ORDER BY date ASC
               ) AS rn
        FROM bar_1d
        WHERE date >= make_date(year(CURRENT_DATE), 1, 1)
        AND c IS NOT NULL
    ) t
    WHERE rn = 1
),
-- RSI 14 (approximate from last 15 closes)
rsi_data AS (
    SELECT
        security_id,
        AVG(CASE WHEN delta > 0 THEN delta ELSE 0 END)
            / NULLIF(AVG(CASE WHEN delta < 0 THEN -delta ELSE 0 END), 0) AS rs
    FROM (
        SELECT
            security_id,
            c - LAG(c) OVER (PARTITION BY security_id ORDER BY date) AS delta
        FROM (
            SELECT security_id, c, date,
                   ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
            FROM bar_1d WHERE c IS NOT NULL
        ) t
        WHERE rn <= 15
    ) d
    WHERE delta IS NOT NULL
    GROUP BY security_id
),
-- Latest factor scores
factor_pivot AS (
    SELECT
        issuer_id,
        MAX(CASE WHEN factor = 'momentum'  THEN pct_universe END) AS momentum_pct,
        MAX(CASE WHEN factor = 'low_vol'   THEN pct_universe END) AS low_vol_pct,
        MAX(CASE WHEN factor = 'size'      THEN pct_universe END) AS size_pct,
        MAX(CASE WHEN factor = 'value'     THEN pct_universe END) AS value_pct,
        MAX(CASE WHEN factor = 'quality'   THEN pct_universe END) AS quality_pct,
        MAX(CASE WHEN factor = 'growth'    THEN pct_universe END) AS growth_pct,
        MAX(CASE WHEN factor = 'cerno_score' THEN raw END)        AS cerno_score
    FROM factor_score
    WHERE date = (SELECT MAX(date) FROM factor_score)
    GROUP BY issuer_id
),
-- Latest fundamentals (TTM revenue, margins, ratios)
fund_latest AS (
    SELECT
        issuer_id,
        SUM(CASE WHEN concept='revenue'          THEN value END) AS revenue_ttm,
        SUM(CASE WHEN concept='gross_profit'     THEN value END) AS gross_profit,
        SUM(CASE WHEN concept='operating_income' THEN value END) AS operating_income,
        SUM(CASE WHEN concept='net_income'       THEN value END) AS net_income,
        MAX(CASE WHEN concept='total_assets'     THEN value END) AS total_assets,
        MAX(CASE WHEN concept='total_equity'     THEN value END) AS total_equity,
        MAX(CASE WHEN concept='short_term_debt'  THEN value END) AS short_term_debt,
        MAX(CASE WHEN concept='long_term_debt'   THEN value END) AS long_term_debt,
        MAX(CASE WHEN concept='current_assets'   THEN value END) AS current_assets,
        MAX(CASE WHEN concept='inventory'        THEN value END) AS inventory,
        MAX(CASE WHEN concept='current_liabilities' THEN value END) AS current_liabilities,
        SUM(CASE WHEN concept='cfo'              THEN value END) AS cfo,
        SUM(CASE WHEN concept='capex'            THEN value END) AS capex,
        SUM(CASE WHEN concept='dividends_paid'   THEN value END) AS dividends_paid
    FROM (
        SELECT issuer_id, concept, value,
               ROW_NUMBER() OVER (
                   PARTITION BY issuer_id, concept
                   ORDER BY filed_at DESC
               ) AS rn
        FROM fundamental_fact
        WHERE filed_at <= CURRENT_DATE AND period_type = 'annual'
    ) f
    WHERE rn = 1
    GROUP BY f.issuer_id
),
-- Sentiment (last 30 days)
sentiment_latest AS (
    SELECT
        issuer_id,
        AVG(mean) AS sentiment_score,
        MAX(buzz_z) AS buzz_z,
        MAX(surprise_z) AS surprise_z
    FROM sentiment_daily
    WHERE date >= CURRENT_DATE - 30
    GROUP BY issuer_id
)
SELECT
    i.id                AS issuer_id,
    s.id                AS security_id,
    s.ticker,
    i.name,
    i.sector,
    i.industry,

    -- Price
    lb.price,
    -- Returns
    CASE WHEN bp.p_1d  > 0 THEN (lb.price - bp.p_1d)  / bp.p_1d  END AS pct_chg_1d,
    CASE WHEN bp.p_1w  > 0 THEN (lb.price - bp.p_1w)  / bp.p_1w  END AS pct_chg_1w,
    CASE WHEN bp.p_1m  > 0 THEN (lb.price - bp.p_1m)  / bp.p_1m  END AS pct_chg_1m,
    CASE WHEN bp.p_3m  > 0 THEN (lb.price - bp.p_3m)  / bp.p_3m  END AS pct_chg_3m,
    CASE WHEN yp.p_ytd > 0 THEN (lb.price - yp.p_ytd) / yp.p_ytd END AS pct_chg_ytd,
    CASE WHEN bp.p_1y  > 0 THEN (lb.price - bp.p_1y)  / bp.p_1y  END AS pct_chg_1y,

    -- Volume
    lb.volume,
    av.avg_vol_20d,
    CASE WHEN av.avg_vol_20d > 0 THEN lb.volume / av.avg_vol_20d END AS volume_ratio,

    -- Market cap (mkt_cap in USD)
    lb.price * COALESCE(fi.shares_outstanding, 0) AS mkt_cap,

    -- RSI
    CASE WHEN rd.rs IS NOT NULL
         THEN 100 - 100 / (1 + rd.rs)
    END AS rsi_14,

    -- Beta (from factor scores sub-metric)
    fs_beta.raw AS beta,

    -- Fundamentals (margins and ratios)
    fl.revenue_ttm,
    CASE WHEN fl.revenue_ttm > 0 THEN fl.gross_profit     / fl.revenue_ttm END AS gross_margin,
    CASE WHEN fl.revenue_ttm > 0 THEN fl.operating_income / fl.revenue_ttm END AS operating_margin,
    CASE WHEN fl.revenue_ttm > 0 THEN fl.net_income       / fl.revenue_ttm END AS net_margin,
    CASE WHEN fl.total_equity > 0 THEN fl.net_income      / fl.total_equity END AS roe,
    CASE WHEN fl.total_assets > 0 THEN fl.net_income      / fl.total_assets END AS roa,
    CASE WHEN fl.total_equity > 0
         THEN (COALESCE(fl.short_term_debt, 0) + COALESCE(fl.long_term_debt, 0)) / fl.total_equity
    END AS debt_equity,
    CASE WHEN fl.current_liabilities > 0
         THEN (fl.current_assets - COALESCE(fl.inventory, 0)) / fl.current_liabilities
    END AS quick_ratio,

    -- Valuation multiples (pre-computed from valuation routes, or recomputed here)
    CASE WHEN fl.net_income > 0 AND fi.shares_outstanding > 0
         THEN (lb.price * fi.shares_outstanding) / fl.net_income
    END AS pe_ttm,
    NULL::DOUBLE AS ev_ebitda,   -- complex; deferred to factor_score sub-metric
    CASE WHEN fl.revenue_ttm > 0 AND fi.shares_outstanding > 0
         THEN (lb.price * fi.shares_outstanding) / fl.revenue_ttm
    END AS ps_ttm,
    CASE WHEN fl.total_equity > 0 AND fi.shares_outstanding > 0
         THEN (lb.price * fi.shares_outstanding) / fl.total_equity
    END AS pb,
    NULL::DOUBLE AS ev,          -- complex; needs net debt
    CASE WHEN fi.shares_outstanding > 0 AND lb.price > 0
              AND fl.cfo IS NOT NULL AND fl.capex IS NOT NULL
         THEN (fl.cfo + COALESCE(fl.capex, 0)) / (lb.price * fi.shares_outstanding)
    END AS fcf_yield,
    CASE WHEN fi.shares_outstanding > 0 AND lb.price > 0 AND fl.dividends_paid IS NOT NULL
         THEN ABS(fl.dividends_paid) / (lb.price * fi.shares_outstanding)
    END AS div_yield,

    -- Factor percentiles
    fp.momentum_pct,
    fp.low_vol_pct,
    fp.size_pct,
    fp.value_pct,
    fp.quality_pct,
    fp.growth_pct,
    fp.cerno_score,

    -- Sentiment
    sl.sentiment_score,
    sl.buzz_z,
    sl.surprise_z,

    NOW() AS refreshed_at
FROM issuer i
JOIN security s ON s.issuer_id = i.id AND s.active = TRUE
    AND (s.type IS NULL OR s.type IN ('stock', 'common', 'cs'))
JOIN latest_bar lb ON lb.security_id = s.id
LEFT JOIN back_prices bp ON bp.security_id = s.id
LEFT JOIN ytd_prices yp ON yp.security_id = s.id
LEFT JOIN avg_vol av ON av.security_id = s.id
LEFT JOIN rsi_data rd ON rd.security_id = s.id
LEFT JOIN factor_pivot fp ON fp.issuer_id = i.id
LEFT JOIN fund_latest fl ON fl.issuer_id = i.id
LEFT JOIN sentiment_latest sl ON sl.issuer_id = i.id
-- Shares outstanding for mkt_cap: get from fundamental_fact
LEFT JOIN (
    SELECT issuer_id, value AS shares_outstanding
    FROM (
        SELECT issuer_id, value,
               ROW_NUMBER() OVER (PARTITION BY issuer_id ORDER BY filed_at DESC) AS rn
        FROM fundamental_fact
        WHERE concept = 'shares_outstanding' AND filed_at <= CURRENT_DATE
    ) t WHERE rn = 1
) fi ON fi.issuer_id = i.id
-- Beta from factor_score sub-metrics
LEFT JOIN (
    SELECT issuer_id, raw
    FROM (
        SELECT issuer_id, raw,
               ROW_NUMBER() OVER (PARTITION BY issuer_id ORDER BY date DESC) AS rn
        FROM factor_score
        WHERE factor = 'low_vol_beta'
    ) t WHERE rn = 1
) fs_beta ON fs_beta.issuer_id = i.id
"""


def refresh_screen_table(duck: DuckDB) -> int:
    """Rebuild the screen_row wide table. Returns count of rows written."""
    with duck.cursor() as cur:
        cur.execute("DELETE FROM screen_row")
        cur.execute(_BUILD_SQL)
        row = cur.execute("SELECT COUNT(*) FROM screen_row").fetchone()
    count = int(row[0]) if row else 0
    log.info("screen_row refreshed: %d rows", count)
    return count


# ---------------------------------------------------------------------------
# Run screen (SC-2 / SC-3 / SC-4)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ScreenRow:
    ticker: str
    name: str
    sector: str | None
    industry: str | None
    price: float | None
    pct_chg_1d: float | None
    pct_chg_1w: float | None
    pct_chg_1m: float | None
    pct_chg_3m: float | None
    pct_chg_ytd: float | None
    pct_chg_1y: float | None
    volume: float | None
    avg_vol_20d: float | None
    volume_ratio: float | None
    mkt_cap: float | None
    rsi_14: float | None
    beta: float | None
    revenue_ttm: float | None
    gross_margin: float | None
    operating_margin: float | None
    net_margin: float | None
    roe: float | None
    roa: float | None
    debt_equity: float | None
    quick_ratio: float | None
    pe_ttm: float | None
    ev_ebitda: float | None
    ps_ttm: float | None
    pb: float | None
    fcf_yield: float | None
    div_yield: float | None
    momentum_pct: float | None
    low_vol_pct: float | None
    size_pct: float | None
    value_pct: float | None
    quality_pct: float | None
    growth_pct: float | None
    cerno_score: float | None
    sentiment_score: float | None
    buzz_z: float | None
    surprise_z: float | None


_ROW_COLS = [
    "ticker",
    "name",
    "sector",
    "industry",
    "price",
    "pct_chg_1d",
    "pct_chg_1w",
    "pct_chg_1m",
    "pct_chg_3m",
    "pct_chg_ytd",
    "pct_chg_1y",
    "volume",
    "avg_vol_20d",
    "volume_ratio",
    "mkt_cap",
    "rsi_14",
    "beta",
    "revenue_ttm",
    "gross_margin",
    "operating_margin",
    "net_margin",
    "roe",
    "roa",
    "debt_equity",
    "quick_ratio",
    "pe_ttm",
    "ev_ebitda",
    "ps_ttm",
    "pb",
    "fcf_yield",
    "div_yield",
    "momentum_pct",
    "low_vol_pct",
    "size_pct",
    "value_pct",
    "quality_pct",
    "growth_pct",
    "cerno_score",
    "sentiment_score",
    "buzz_z",
    "surprise_z",
]
_ROW_COLS_SET: frozenset[str] = frozenset(_ROW_COLS)


def _safe_col(col: str) -> str:
    if col not in _ROW_COLS_SET:
        raise ValueError(f"invalid sort column: {col!r}")
    return col


def run_screen(
    duck: DuckDB,
    chips: list[FilterChip],
    universe: str = Universe.ALL,
    sort_by: str = "cerno_score",
    sort_desc: bool = True,
    limit: int = 500,
    offset: int = 0,
) -> tuple[list[ScreenRow], int]:
    """Run the screen. Returns (rows, total_matching)."""
    where_clause, params = chips_to_sql(chips)

    sort_col = _safe_col(sort_by) if sort_by in _ROW_COLS_SET else "cerno_score"
    direction = "DESC NULLS LAST" if sort_desc else "ASC NULLS LAST"

    # Universe join/filter
    uni_join, uni_params = _universe_join(universe)
    all_params: list[Any] = [*uni_params, *params]

    uni_cond = ""
    uni_join_sql = ""
    if uni_join.upper().startswith("INNER JOIN"):
        uni_join_sql = uni_join
    elif uni_join.upper().startswith("WHERE"):
        uni_cond = uni_join[5:].strip()

    full_where_parts: list[str] = []
    if uni_cond:
        full_where_parts.append(uni_cond)
    if where_clause:
        full_where_parts.append(where_clause)
    full_where = "WHERE " + " AND ".join(full_where_parts) if full_where_parts else ""

    sel_cols = ", ".join(f"sr.{c}" for c in _ROW_COLS)

    count_sql = f"SELECT COUNT(*) FROM screen_row sr {uni_join_sql} {full_where}"  # noqa: S608
    query_sql = (
        f"SELECT {sel_cols} FROM screen_row sr {uni_join_sql} {full_where}"  # noqa: S608
        f" ORDER BY sr.{sort_col} {direction}"
        f" LIMIT {int(limit)} OFFSET {int(offset)}"
    )

    with duck.cursor() as cur:
        cnt_row = cur.execute(count_sql, all_params).fetchone()
        total = int(cnt_row[0]) if cnt_row else 0
        rows_raw = cur.execute(query_sql, all_params).fetchall()

    rows = [ScreenRow(*r) for r in rows_raw]
    return rows, total


# ---------------------------------------------------------------------------
# Presets (SC-5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Preset:
    id: str
    name: str
    description: str
    query: str
    universe: str = Universe.ALL


PRESETS: list[Preset] = [
    Preset(
        "quality_at_price",
        "Quality at a Reasonable Price",
        "High quality, low-vol businesses trading at a discount to peers.",
        "quality_pct > 0.70 AND value_pct > 0.50 AND cerno_score > 60",
    ),
    Preset(
        "post_earnings_drift",
        "Post-Earnings Drift",
        "Strong earnings surprise, positive momentum, not yet overbought.",
        "surprise_z > 1 AND momentum_pct > 0.60 AND rsi_14 < 70",
    ),
    Preset(
        "oversold_quality",
        "Oversold Quality",
        "High-quality stocks technically oversold with positive sentiment.",
        "quality_pct > 0.65 AND rsi_14 < 35 AND sentiment_score > 0",
    ),
    Preset(
        "growth_at_fair_value",
        "Growth at Fair Value",
        "Top-quartile growth with reasonable valuation.",
        "growth_pct > 0.75 AND ps_ttm < 10 AND momentum_pct > 0.50",
    ),
    Preset(
        "high_fcf_yield",
        "High Free Cash Flow Yield",
        "Strong cash generators with high FCF yield.",
        "fcf_yield > 0.05 AND quality_pct > 0.60 AND debt_equity < 1",
    ),
]


def screen_coverage(duck: DuckDB) -> tuple[int, int]:
    """Return (rows_with_full_data, total_rows) in screen_row."""
    with duck.cursor() as cur:
        full_row = cur.execute(
            "SELECT COUNT(*) FROM screen_row WHERE cerno_score IS NOT NULL"
        ).fetchone()
        total_row = cur.execute("SELECT COUNT(*) FROM screen_row").fetchone()
    full = int(full_row[0]) if full_row else 0
    total = int(total_row[0]) if total_row else 0
    return full, total


def refreshed_at(duck: DuckDB) -> datetime | None:
    """Return the most recent refresh timestamp from screen_row."""
    with duck.cursor() as cur:
        row = cur.execute("SELECT MAX(refreshed_at) FROM screen_row").fetchone()
    if row and row[0] is not None:
        ts: datetime = row[0]
        return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts
    return None
