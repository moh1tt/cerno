-- News / research document store (P2-01, NS-1, NS-13).
-- `doc_entity` and `event` are populated by the NLP layer (P2-02); created here so
-- the schema is consistent before that layer is installed.

CREATE TABLE IF NOT EXISTS document (
    id          VARCHAR     PRIMARY KEY,
    type        VARCHAR     NOT NULL,           -- 'news' | 'rss' | 'social' | '8k'
    provider    VARCHAR     NOT NULL,
    url         VARCHAR     NOT NULL,
    title       VARCHAR     NOT NULL,
    body_path   VARCHAR,                        -- path to .gz body file; NULL when no full text
    summary     VARCHAR,
    published_at TIMESTAMPTZ NOT NULL,
    ingested_at  TIMESTAMPTZ NOT NULL,
    simhash     UBIGINT                         -- 64-bit SimHash fingerprint for dedup
);

CREATE INDEX IF NOT EXISTS doc_published ON document (published_at DESC);

-- Symbol tags written at ingest time (ticker → doc); entity-level enrichment (issuer_id,
-- sentiment) is added by the NLP layer in P2-02.
CREATE TABLE IF NOT EXISTS doc_symbol (
    doc_id      VARCHAR     NOT NULL REFERENCES document(id),
    symbol      VARCHAR     NOT NULL
);

CREATE INDEX IF NOT EXISTS doc_symbol_sym ON doc_symbol (symbol, doc_id);

-- Entity-level sentiment; filled by NLP (P2-02). Created here for schema consistency.
CREATE TABLE IF NOT EXISTS doc_entity (
    doc_id      VARCHAR     NOT NULL REFERENCES document(id),
    issuer_id   VARCHAR     NOT NULL,
    confidence  FLOAT,
    sentiment   FLOAT,                          -- -1..1
    relevance   FLOAT
);

CREATE INDEX IF NOT EXISTS doc_entity_issuer ON doc_entity (issuer_id, doc_id);
