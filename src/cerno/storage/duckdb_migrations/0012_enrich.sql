-- Lexicon-tier enrichment output (P2-02, NS-2/3/6).
-- NLP and LLM tiers overwrite rows via UPSERT (higher `tier` wins).
-- Sentiment series aggregates are computed on read (or by a periodic rollup).

CREATE TABLE IF NOT EXISTS doc_enrich (
    doc_id      VARCHAR PRIMARY KEY REFERENCES document(id),
    sentiment   FLOAT,                              -- -1..1 (NULL = no signal)
    event_type  VARCHAR,                            -- e.g. 'earnings_beat', 'upgrade'
    event_label VARCHAR,                            -- human-readable label
    tier        VARCHAR     NOT NULL DEFAULT 'lexicon',   -- 'lexicon' | 'onnx' | 'llm'
    enriched_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS enrich_event ON doc_enrich (event_type, enriched_at DESC);
