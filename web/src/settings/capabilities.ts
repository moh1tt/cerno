// SPDX-License-Identifier: AGPL-3.0-or-later
/** Plain names for capability ids (`cerno.plugin_sdk.Capability`), grouped for Settings. */

export const CAPABILITY_LABELS: Record<string, string> = {
  "reference.search": "Ticker search",
  "reference.profile": "Company profiles",
  "reference.universe": "List of securities",
  "reference.identifiers": "Security identifiers (FIGI)",
  "reference.cusip": "CUSIP lookup",
  "quotes.snapshot": "Quotes",
  "quotes.stream": "Live quote stream",
  "bars.daily": "Daily prices",
  "bars.intraday": "Intraday prices",
  "fundamentals.statements": "Financial statements",
  "fundamentals.facts_asreported": "As-reported facts",
  "fundamentals.shares": "Shares outstanding",
  "estimates.consensus": "Analyst estimates",
  "estimates.surprises": "Earnings surprises",
  "corporate.splits": "Splits",
  "corporate.dividends": "Dividends",
  "calendar.earnings": "Earnings calendar",
  "ownership.insiders": "Insider trades",
  "ownership.institutions": "Institutional holders",
  "ownership.13f_datasets": "13F data sets",
  "ownership.13f_holdings": "13F holdings download",
  "news.headlines": "News",
  "news.stream": "Live news",
  "filings.list": "Filings",
  "filings.latest": "Latest filings (all companies)",
  "filings.document": "Filing documents",
  "transcripts.get": "Call transcripts",
  "social.mentions": "Social mentions",
  "macro.series": "Macro series",
  "llm.chat": "Copilot model",
  "llm.embed": "Embeddings",
};

export const capabilityLabel = (id: string) => CAPABILITY_LABELS[id] ?? id;

/** Move `id` to `to` (clamped); returns a new array. */
export function moveItem<T>(items: readonly T[], from: number, to: number): T[] {
  const next = [...items];
  const target = Math.max(0, Math.min(items.length - 1, to));
  const [item] = next.splice(from, 1);
  if (item === undefined) return next;
  next.splice(target, 0, item);
  return next;
}
