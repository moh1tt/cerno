-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Market data schema (03-architecture §6). Issuer-level: fundamentals, news, graph.
-- Security-level: prices. Every provider-sourced row records `provider`.

CREATE TABLE issuer (
    id          VARCHAR PRIMARY KEY,
    name        VARCHAR NOT NULL,
    cik         VARCHAR,
    lei         VARCHAR,
    country     VARCHAR,
    sector      VARCHAR,
    industry    VARCHAR,
    description VARCHAR,
    website     VARCHAR
);
CREATE INDEX issuer_cik ON issuer (cik);

CREATE TABLE security (
    id          VARCHAR PRIMARY KEY,
    issuer_id   VARCHAR NOT NULL,
    figi        VARCHAR,
    ticker      VARCHAR NOT NULL,
    exchange    VARCHAR,
    type        VARCHAR,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    listed_at   DATE,
    delisted_at DATE
);
CREATE INDEX security_ticker ON security (ticker);
CREATE INDEX security_issuer ON security (issuer_id);

CREATE TABLE ticker_history (
    security_id VARCHAR NOT NULL,
    ticker      VARCHAR NOT NULL,
    valid_from  DATE NOT NULL,
    valid_to    DATE,
    PRIMARY KEY (security_id, valid_from)
);

CREATE TABLE bar_1d (
    security_id VARCHAR NOT NULL,
    date        DATE NOT NULL,
    o DOUBLE, h DOUBLE, l DOUBLE, c DOUBLE, v DOUBLE,
    adj_close   DOUBLE,
    provider    VARCHAR NOT NULL,
    PRIMARY KEY (security_id, date)
);

CREATE TABLE bar_1m (
    security_id VARCHAR NOT NULL,
    ts          TIMESTAMPTZ NOT NULL,
    o DOUBLE, h DOUBLE, l DOUBLE, c DOUBLE, v DOUBLE,
    provider    VARCHAR NOT NULL,
    PRIMARY KEY (security_id, ts)
);

-- Point-in-time: a value is known from `filed_at`; restatements are new rows.
CREATE TABLE fundamental_fact (
    issuer_id   VARCHAR NOT NULL,
    concept     VARCHAR NOT NULL,
    period_type VARCHAR NOT NULL,
    period_end  DATE NOT NULL,
    value       DOUBLE,
    unit        VARCHAR,
    filed_at    TIMESTAMPTZ NOT NULL,
    accession   VARCHAR,
    provider    VARCHAR NOT NULL
);
CREATE INDEX fundamental_fact_lookup ON fundamental_fact (issuer_id, concept, period_end);

CREATE TABLE factor_score (
    issuer_id    VARCHAR NOT NULL,
    date         DATE NOT NULL,
    factor       VARCHAR NOT NULL,
    raw          DOUBLE,
    z            DOUBLE,
    pct_universe DOUBLE,
    pct_industry DOUBLE,
    PRIMARY KEY (issuer_id, date, factor)
);

CREATE TABLE document (
    id           VARCHAR PRIMARY KEY,
    type         VARCHAR NOT NULL,
    provider     VARCHAR NOT NULL,
    url          VARCHAR,
    title        VARCHAR,
    body_path    VARCHAR,
    published_at TIMESTAMPTZ,
    ingested_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX document_published ON document (published_at);

CREATE TABLE doc_entity (
    doc_id     VARCHAR NOT NULL,
    issuer_id  VARCHAR NOT NULL,
    confidence DOUBLE,
    sentiment  DOUBLE,
    relevance  DOUBLE,
    PRIMARY KEY (doc_id, issuer_id)
);
CREATE INDEX doc_entity_issuer ON doc_entity (issuer_id);

CREATE TABLE event (
    id         VARCHAR PRIMARY KEY,
    doc_id     VARCHAR,
    issuer_id  VARCHAR NOT NULL,
    type       VARCHAR NOT NULL,
    importance DOUBLE,
    ts         TIMESTAMPTZ NOT NULL,
    payload    JSON
);
CREATE INDEX event_issuer_ts ON event (issuer_id, ts);

CREATE TABLE sentiment_daily (
    issuer_id  VARCHAR NOT NULL,
    date       DATE NOT NULL,
    mean       DOUBLE,
    wmean      DOUBLE,
    n_docs     INTEGER,
    buzz_z     DOUBLE,
    surprise_z DOUBLE,
    PRIMARY KEY (issuer_id, date)
);

CREATE TABLE relationship (
    id             VARCHAR PRIMARY KEY,
    src_id         VARCHAR NOT NULL,
    dst_id         VARCHAR NOT NULL,
    type           VARCHAR NOT NULL,
    weight         DOUBLE,
    weight_kind    VARCHAR,
    confidence     DOUBLE,
    method         VARCHAR,
    source_dataset VARCHAR,
    valid_from     DATE,
    valid_to       DATE
);
CREATE INDEX relationship_src ON relationship (src_id);
CREATE INDEX relationship_dst ON relationship (dst_id);

CREATE TABLE relationship_evidence (
    relationship_id VARCHAR NOT NULL,
    doc_ref         VARCHAR,
    quote           VARCHAR,
    url             VARCHAR,
    extracted_by    VARCHAR
);
CREATE INDEX relationship_evidence_rel ON relationship_evidence (relationship_id);

CREATE TABLE exposure_precomputed (
    center_id VARCHAR NOT NULL,
    node_id   VARCHAR NOT NULL,
    tier      INTEGER NOT NULL,
    direction VARCHAR NOT NULL,
    exposure  DOUBLE,
    best_path JSON,
    as_of     DATE NOT NULL,
    PRIMARY KEY (center_id, node_id, direction, as_of)
);
