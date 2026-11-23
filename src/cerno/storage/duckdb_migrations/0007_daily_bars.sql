-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Daily bars (MD-30, MD-32): `bar_1d` holds RAW (unadjusted) prices; splits and dividends
-- live in `corporate_action`, and split/total-return series are computed on read.

-- What has been fetched per security: the stored range, when, from whom, and whether the
-- backfill reached the start of the provider's history.
ALTER TABLE security ADD COLUMN bars_from DATE;
ALTER TABLE security ADD COLUMN bars_to DATE;
ALTER TABLE security ADD COLUMN bars_at TIMESTAMPTZ;
ALTER TABLE security ADD COLUMN bars_provider VARCHAR;
ALTER TABLE security ADD COLUMN bars_complete BOOLEAN DEFAULT false;
ALTER TABLE security ADD COLUMN actions_at TIMESTAMPTZ;

CREATE TABLE corporate_action (
    security_id VARCHAR NOT NULL,
    ex_date     DATE NOT NULL,
    kind        VARCHAR NOT NULL,   -- 'split' | 'dividend'
    ratio       DOUBLE,             -- split: new shares per old share (4-for-1 = 4)
    amount      DOUBLE,             -- dividend: cash per share as paid (not split-adjusted)
    provider    VARCHAR NOT NULL,
    PRIMARY KEY (security_id, ex_date, kind)
);
