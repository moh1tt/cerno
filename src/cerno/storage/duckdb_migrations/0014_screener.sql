-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Wide "screen table" for the screener (P2-05, SC-1/SC-6).
-- Rebuilt nightly by the refresh_screen_table job; queried at < 1 s via DuckDB.

CREATE TABLE screen_row (
    -- Identity
    issuer_id       VARCHAR NOT NULL PRIMARY KEY,
    security_id     VARCHAR NOT NULL,
    ticker          VARCHAR NOT NULL,
    name            VARCHAR NOT NULL,
    sector          VARCHAR,
    industry        VARCHAR,

    -- Price / returns (fractions, e.g. 0.05 = +5 %)
    price           DOUBLE,
    pct_chg_1d      DOUBLE,
    pct_chg_1w      DOUBLE,
    pct_chg_1m      DOUBLE,
    pct_chg_3m      DOUBLE,
    pct_chg_ytd     DOUBLE,
    pct_chg_1y      DOUBLE,

    -- Volume
    volume          DOUBLE,
    avg_vol_20d     DOUBLE,
    volume_ratio    DOUBLE,     -- volume / avg_vol_20d

    -- Market cap (USD)
    mkt_cap         DOUBLE,

    -- Technicals
    rsi_14          DOUBLE,
    beta            DOUBLE,

    -- Fundamentals (TTM USD)
    revenue_ttm     DOUBLE,
    gross_margin    DOUBLE,     -- gross_profit / revenue
    operating_margin DOUBLE,   -- operating_income / revenue
    net_margin      DOUBLE,     -- net_income / revenue
    roe             DOUBLE,     -- net_income / total_equity
    roa             DOUBLE,     -- net_income / total_assets
    debt_equity     DOUBLE,     -- (short_term_debt + long_term_debt) / total_equity
    quick_ratio     DOUBLE,     -- (current_assets - inventory) / current_liabilities

    -- Valuation multiples
    pe_ttm          DOUBLE,
    ev_ebitda       DOUBLE,
    ps_ttm          DOUBLE,
    pb              DOUBLE,
    ev              DOUBLE,
    fcf_yield       DOUBLE,
    div_yield       DOUBLE,

    -- Factor percentiles (0-100; from factor_score.pct_universe)
    momentum_pct    DOUBLE,
    low_vol_pct     DOUBLE,
    size_pct        DOUBLE,
    value_pct       DOUBLE,
    quality_pct     DOUBLE,
    growth_pct      DOUBLE,
    cerno_score     DOUBLE,     -- 0-100 Cerno composite score

    -- Sentiment (from sentiment_daily, last 30 days)
    sentiment_score DOUBLE,     -- mean -1..1
    buzz_z          DOUBLE,
    surprise_z      DOUBLE,

    refreshed_at    TIMESTAMPTZ NOT NULL
);

CREATE INDEX screen_row_ticker   ON screen_row (ticker);
CREATE INDEX screen_row_sector   ON screen_row (sector);
CREATE INDEX screen_row_mkt_cap  ON screen_row (mkt_cap DESC);
CREATE INDEX screen_row_cerno    ON screen_row (cerno_score DESC NULLS LAST);
