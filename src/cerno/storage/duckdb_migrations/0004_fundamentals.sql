-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Standardized fundamentals (MD-40, MD-42) and shares outstanding (MD-44).
-- fundamental_fact.concept holds a standardized item id (data/fundamentals/xbrl_map.yaml);
-- source_concept is the XBRL tag it came from, or 'derived'. One row per item, period and
-- filing: a later filing re-reporting a period is a new row (restatements stay visible).

ALTER TABLE fundamental_fact ADD COLUMN period_start DATE;
ALTER TABLE fundamental_fact ADD COLUMN form VARCHAR;
ALTER TABLE fundamental_fact ADD COLUMN source_concept VARCHAR;

CREATE TABLE shares_outstanding (
    issuer_id VARCHAR NOT NULL,
    as_of     DATE NOT NULL,
    shares    DOUBLE NOT NULL,
    filed_at  TIMESTAMPTZ,
    provider  VARCHAR NOT NULL
);
CREATE INDEX shares_outstanding_issuer ON shares_outstanding (issuer_id, as_of);

ALTER TABLE issuer ADD COLUMN fundamentals_at TIMESTAMPTZ;   -- last facts fetch
ALTER TABLE issuer ADD COLUMN fundamentals_provider VARCHAR;
