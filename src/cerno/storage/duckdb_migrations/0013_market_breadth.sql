-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Market breadth snapshots and factor long-short returns (P2-04, SM-20/SM-30).

CREATE TABLE breadth_snapshot (
    date            DATE NOT NULL,
    universe        VARCHAR NOT NULL,       -- 'sp500' | 'r2000' | 'all'
    pct_above_50    FLOAT,                  -- fraction 0-1
    pct_above_200   FLOAT,
    advances        INTEGER,
    declines        INTEGER,
    unchanged       INTEGER,
    ad_line         FLOAT,                  -- running advance-decline cumulative
    mcclellan_osc   FLOAT,                  -- 19-day EMA(net) - 39-day EMA(net)
    PRIMARY KEY (date, universe)
);

CREATE TABLE factor_return (
    date            DATE    NOT NULL,
    factor          VARCHAR NOT NULL,       -- matches factor id in factor_score
    long_ret        FLOAT,                  -- equal-weight avg return, top quintile
    short_ret       FLOAT,                  -- equal-weight avg return, bottom quintile
    ls_ret          FLOAT,                  -- long_ret - short_ret
    PRIMARY KEY (date, factor)
);
