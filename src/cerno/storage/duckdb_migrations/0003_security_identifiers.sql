-- SPDX-License-Identifier: AGPL-3.0-or-later
-- FIGIs and security types from reference.identifiers (MD-10, MD-14).
-- Once identified_at is set, the stored type wins over universe providers' guesses.

ALTER TABLE security ADD COLUMN share_class_figi VARCHAR;
ALTER TABLE security ADD COLUMN identified_at TIMESTAMPTZ;   -- last identifiers lookup
ALTER TABLE security ADD COLUMN identifier_provider VARCHAR;
