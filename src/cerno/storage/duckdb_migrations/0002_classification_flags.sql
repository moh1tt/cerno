-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Classification (MD-13) and universe flags (MD-14).
-- issuer.sector / issuer.industry hold taxonomy ids (data/taxonomy/taxonomy.yaml).

ALTER TABLE issuer ADD COLUMN sic VARCHAR;
ALTER TABLE issuer ADD COLUMN classified_by VARCHAR;      -- 'sic' | 'override' | NULL
ALTER TABLE issuer ADD COLUMN profiled_at TIMESTAMPTZ;    -- last reference.profile fetch
ALTER TABLE issuer ADD COLUMN profile_provider VARCHAR;

-- ETFs: the taxonomy sector or industry a sector/industry fund follows.
ALTER TABLE security ADD COLUMN tracks VARCHAR;

-- Index membership over time (security-level: GOOG and GOOGL are both members).
CREATE TABLE index_member (
    index_id    VARCHAR NOT NULL,
    security_id VARCHAR NOT NULL,
    valid_from  DATE NOT NULL,
    valid_to    DATE,
    PRIMARY KEY (index_id, security_id, valid_from)
);
CREATE INDEX index_member_security ON index_member (security_id);
