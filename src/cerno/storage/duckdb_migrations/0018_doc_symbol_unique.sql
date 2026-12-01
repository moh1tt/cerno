-- Add unique constraint to doc_symbol so ON CONFLICT (doc_id, symbol) works in DuckDB 2.x.
-- DuckDB 2.0 dropped support for INSERT OR IGNORE on tables without a PK/unique constraint.
-- Rebuild the table deduplicated first to handle any existing duplicate rows.
CREATE TABLE doc_symbol_new AS
    SELECT DISTINCT doc_id, symbol FROM doc_symbol;

DROP TABLE doc_symbol;

ALTER TABLE doc_symbol_new RENAME TO doc_symbol;

ALTER TABLE doc_symbol ADD CONSTRAINT doc_symbol_pk UNIQUE (doc_id, symbol);

CREATE INDEX IF NOT EXISTS doc_symbol_sym ON doc_symbol (symbol, doc_id);
