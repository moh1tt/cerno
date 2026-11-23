-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Standardized statements from other providers (FMP, Alpha Vantage) that fill gaps in
-- SEC filings (MD-41). Their rows sit in fundamental_fact under their own provider id.

ALTER TABLE issuer ADD COLUMN overlay_at TIMESTAMPTZ;
ALTER TABLE issuer ADD COLUMN overlay_provider VARCHAR;
