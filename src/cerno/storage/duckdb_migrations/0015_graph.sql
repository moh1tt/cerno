-- Graph entity, edge, and evidence tables (P2-07, RG-1..RG-4)
-- Loaded from data/graph/entities.jsonl + edges.jsonl on startup.
-- DuckDB is append-only here; re-ingest rebuilds from scratch.

CREATE TABLE IF NOT EXISTS graph_entity (
    id          VARCHAR PRIMARY KEY,  -- "cik:0000320193" | "org:foxconn"
    name        VARCHAR NOT NULL,
    kind        VARCHAR NOT NULL,     -- "issuer" | "private"
    ticker      VARCHAR,
    country     VARCHAR
);

CREATE TABLE IF NOT EXISTS graph_edge (
    id               VARCHAR PRIMARY KEY,
    src              VARCHAR NOT NULL,
    dst              VARCHAR NOT NULL,
    type             VARCHAR NOT NULL,  -- SUPPLIES | COMPETES_WITH | …
    weight           DOUBLE,
    weight_kind      VARCHAR,
    confidence       DOUBLE NOT NULL,
    method           VARCHAR NOT NULL,
    valid_from       DATE NOT NULL,
    valid_to         DATE,
    last_verified_at DATE NOT NULL,
    note             VARCHAR
);

CREATE TABLE IF NOT EXISTS graph_evidence (
    edge_id  VARCHAR NOT NULL REFERENCES graph_edge(id),
    url      VARCHAR NOT NULL,
    quote    VARCHAR NOT NULL,
    form     VARCHAR NOT NULL,
    filed    DATE NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_graph_edge_src ON graph_edge (src);
CREATE INDEX IF NOT EXISTS ix_graph_edge_dst ON graph_edge (dst);
CREATE INDEX IF NOT EXISTS ix_graph_evidence_edge ON graph_evidence (edge_id);
