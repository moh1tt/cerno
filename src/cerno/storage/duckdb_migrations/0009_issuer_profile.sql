-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Company profile details for the ticker page (EQ-3); description and website exist (0001).
ALTER TABLE issuer ADD COLUMN employees BIGINT;
ALTER TABLE issuer ADD COLUMN ipo_date DATE;
