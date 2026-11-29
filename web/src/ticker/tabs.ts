// SPDX-License-Identifier: AGPL-3.0-or-later
/** Ticker page sections (EQ-*). Kept apart from the page so the route's search validation
 * doesn't pull the chart library into the entry chunk. */
export const TABS = [
  { id: "overview", label: "Overview" },
  { id: "chart", label: "Chart" },
  { id: "financials", label: "Financials" },
  { id: "valuation", label: "Valuation" },
  { id: "factors", label: "Factors" },
  { id: "estimates", label: "Estimates", arrives: "Phase 2" },
  { id: "news", label: "News & Sentiment", arrives: "Phase 2" },
  { id: "graph", label: "Graph", arrives: "Phase 2" },
  { id: "options", label: "Options" },
  { id: "ownership", label: "Ownership" },
  { id: "filings", label: "Filings" },
  { id: "peers", label: "Peers" },
] as const;

export type TabId = (typeof TABS)[number]["id"];
