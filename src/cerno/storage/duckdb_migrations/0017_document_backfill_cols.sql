-- Backfill columns that 0011 missed on databases created before the news schema
-- was finalised. `CREATE TABLE IF NOT EXISTS` in 0011 silently left these out when
-- the `document` table already existed from an earlier schema iteration.
ALTER TABLE document ADD COLUMN IF NOT EXISTS summary   VARCHAR;
ALTER TABLE document ADD COLUMN IF NOT EXISTS simhash   UBIGINT;
