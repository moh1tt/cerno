-- Tier-2/3 exposure precompute table (P3-03, RG-2..RG-9)
-- Populated nightly by compute_graph_exposure job; rebuilt on each run.

CREATE TABLE IF NOT EXISTS exposure_precomputed (
    center_id   VARCHAR NOT NULL,  -- entity whose perspective (source)
    node_id     VARCHAR NOT NULL,  -- counterparty entity id
    tier        INTEGER NOT NULL,  -- 1, 2, or 3
    exposure    DOUBLE  NOT NULL,  -- product(weights) × product(confidences) along best path
    best_path   VARCHAR NOT NULL,  -- JSON array of edge ids for the best path
    computed_at TIMESTAMP NOT NULL DEFAULT current_timestamp,
    PRIMARY KEY (center_id, node_id)
);

CREATE INDEX IF NOT EXISTS ix_exposure_center ON exposure_precomputed (center_id);
CREATE INDEX IF NOT EXISTS ix_exposure_node   ON exposure_precomputed (node_id);
