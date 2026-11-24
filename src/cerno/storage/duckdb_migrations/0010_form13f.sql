-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Institutional holders (P1-07c, EQ-70): SEC's quarterly Form 13F data sets, loaded by the
-- opt-in `sync_13f` job. Reports are known from `filed_at` (point in time, rule 5).

-- One row per data set (quarterly file) loaded.
CREATE TABLE f13_dataset (
    id         VARCHAR PRIMARY KEY,
    label      VARCHAR NOT NULL,
    filed_from DATE NOT NULL,
    filed_to   DATE NOT NULL,
    filings    INTEGER NOT NULL,
    holdings   BIGINT NOT NULL,
    provider   VARCHAR NOT NULL,
    loaded_at  TIMESTAMPTZ NOT NULL
);

-- One row per 13F-HR / 13F-HR/A report.
CREATE TABLE f13_filing (
    accession      VARCHAR PRIMARY KEY,
    dataset_id     VARCHAR NOT NULL,
    filer_cik      VARCHAR NOT NULL,
    filer_name     VARCHAR NOT NULL,
    form           VARCHAR NOT NULL,
    period         DATE NOT NULL,
    filed_at       TIMESTAMPTZ NOT NULL,
    amendment_type VARCHAR            -- NULL (original), 'restatement' or 'new_holdings'
);
CREATE INDEX f13_filing_period ON f13_filing (period, filer_cik);

-- Share positions as reported (a report may list one CUSIP on several lines).
CREATE TABLE f13_holding (
    accession VARCHAR NOT NULL,
    cusip     VARCHAR NOT NULL,
    shares    DOUBLE NOT NULL,
    value_usd DOUBLE NOT NULL
);
CREATE INDEX f13_holding_cusip ON f13_holding (cusip);

-- What each reported CUSIP is: the name filers gave it, and the US listing OpenFIGI maps it
-- to (`security_id` NULL when unmapped or not in the universe).
CREATE TABLE f13_cusip (
    cusip         VARCHAR PRIMARY KEY,
    issuer_name   VARCHAR NOT NULL,
    reported_figi VARCHAR,
    holders       INTEGER NOT NULL DEFAULT 0,  -- reports listing it, for mapping order
    value_usd     DOUBLE NOT NULL DEFAULT 0,
    symbol        VARCHAR,
    figi          VARCHAR,
    security_type VARCHAR,
    security_id   VARCHAR,
    mapped_at     TIMESTAMPTZ,                -- last OpenFIGI lookup (NULL: never)
    map_provider  VARCHAR
);
CREATE INDEX f13_cusip_security ON f13_cusip (security_id);
