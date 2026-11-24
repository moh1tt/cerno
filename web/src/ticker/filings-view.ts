// SPDX-License-Identifier: AGPL-3.0-or-later
/** Filings tab state (EQ-80..82), kept apart from the tab so route validation stays light. */
import type { FormGroup } from "../lib/api/use-filings";

export type FilingsFilter = FormGroup | "all";

export interface FilingsView {
  group: FilingsFilter;
  /** Open filing (accession number). */
  acc?: string | undefined;
  /** Open section id ("1A", "II-1A", "2.02"). */
  sec?: string | undefined;
  /** Show risk-factor changes against the prior 10-K. */
  diff: boolean;
}

export const FILING_GROUPS: readonly { id: FilingsFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "annual", label: "Annual" },
  { id: "quarterly", label: "Quarterly" },
  { id: "current", label: "8-K" },
  { id: "proxy", label: "Proxy" },
  { id: "insider", label: "Insider" },
  { id: "ownership", label: "13D/G" },
  { id: "registration", label: "Registration" },
  { id: "other", label: "Other" },
];

export const ACCESSION = /^\d{10}-\d{2}-\d{6}$/;
export const SECTION_ID = /^[A-Za-z0-9.-]{1,12}$/;

const FORM_NAMES: Record<string, string> = {
  "10-K": "Annual report",
  "10-Q": "Quarterly report",
  "8-K": "Current report",
  "20-F": "Annual report (foreign issuer)",
  "40-F": "Annual report (Canadian issuer)",
  "6-K": "Current report (foreign issuer)",
  "DEF 14A": "Proxy statement",
  DEFA14A: "Additional proxy materials",
  "PRE 14A": "Preliminary proxy statement",
  "3": "Initial insider holdings",
  "4": "Insider transaction",
  "5": "Annual insider transactions",
  "144": "Proposed insider sale",
  "SC 13D": "Activist stake (5%+)",
  "SC 13G": "Passive stake (5%+)",
  "SCHEDULE 13D": "Activist stake (5%+)",
  "SCHEDULE 13G": "Passive stake (5%+)",
  "S-1": "IPO registration",
  "S-3": "Shelf registration",
  "S-8": "Employee share plan registration",
};

/** What a filing is, in words: SEC's own description unless it only repeats the form. */
export function describeFiling(form: string, description: string | null | undefined): string {
  const base = form.toUpperCase().replace(/\/A$/, "");
  const amended = base !== form.toUpperCase() ? " (amended)" : "";
  const d = (description ?? "").trim();
  const norm = (s: string) =>
    s
      .toUpperCase()
      .replace(/^FORM\s+/, "")
      .replace(/\s+/g, " ");
  if (d && norm(d) !== norm(form) && norm(d) !== base) return d;
  return FORM_NAMES[base] ? FORM_NAMES[base] + amended : "";
}
