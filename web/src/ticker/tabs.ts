// SPDX-License-Identifier: AGPL-3.0-or-later
/** Ticker page sections (EQ-*). Kept apart from the page so the route's search validation
 * doesn't pull the chart library into the entry chunk. */
export const TABS = [
  { id: "overview", label: "Overview" },
  { id: "chart", label: "Chart", arrives: "P1-06b" },
  { id: "financials", label: "Financials", arrives: "P1-07" },
  { id: "valuation", label: "Valuation", arrives: "P1-07" },
  { id: "factors", label: "Factors", arrives: "Phase 2" },
  { id: "estimates", label: "Estimates", arrives: "Phase 2" },
  { id: "news", label: "News & Sentiment", arrives: "Phase 2" },
  { id: "graph", label: "Graph", arrives: "Phase 2" },
  { id: "ownership", label: "Ownership", arrives: "P1-07" },
  { id: "filings", label: "Filings", arrives: "P1-07" },
  { id: "peers", label: "Peers", arrives: "P1-07" },
] as const;

export type TabId = (typeof TABS)[number]["id"];
