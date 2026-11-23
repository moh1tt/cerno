-- SPDX-License-Identifier: AGPL-3.0-or-later
-- EDGAR filing watcher (P1-03d): each company's newest periodic report (10-K/10-Q/20-F/40-F
-- and amendments) seen in SEC's latest-filings feed, so its statements are refreshed as soon
-- as it files rather than on the 30-day cycle.

ALTER TABLE issuer ADD COLUMN report_at TIMESTAMPTZ;
ALTER TABLE issuer ADD COLUMN report_form VARCHAR;
ALTER TABLE issuer ADD COLUMN report_accession VARCHAR;

-- How far each polled feed has been read (acceptance time of the newest entry seen).
CREATE TABLE feed_cursor (
    feed    VARCHAR PRIMARY KEY,
    seen_at TIMESTAMPTZ NOT NULL
);
