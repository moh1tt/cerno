-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Intraday rolling window (MD-31): bar_1m (0001) holds raw minutes as sent by the provider.
ALTER TABLE security ADD COLUMN m1_from TIMESTAMPTZ;     -- oldest time requested
ALTER TABLE security ADD COLUMN m1_to TIMESTAMPTZ;       -- newest stored minute
ALTER TABLE security ADD COLUMN m1_at TIMESTAMPTZ;       -- last fetch
ALTER TABLE security ADD COLUMN m1_provider VARCHAR;
