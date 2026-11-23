// SPDX-License-Identifier: AGPL-3.0-or-later
/** Ticker import for the wizard's "Pick what to track" step: paste or portfolio CSV. */

const TICKER = /^[A-Z0-9][A-Z0-9.\-^=]{0,19}$/;
const HEADER = /^(symbol|ticker|ticker symbol|instrument)$/i;
export const MAX_TICKERS = 500;

export interface ParsedTickers {
  tickers: string[];
  /** Tokens that don't look like tickers, shown so the user can fix them. */
  rejected: string[];
}

function splitCsvLine(line: string): string[] {
  const out: string[] = [];
  let cell = "";
  let quoted = false;
  for (const ch of line) {
    if (ch === '"') quoted = !quoted;
    else if ((ch === "," || ch === ";" || ch === "\t") && !quoted) {
      out.push(cell.trim());
      cell = "";
    } else cell += ch;
  }
  out.push(cell.trim());
  return out;
}

/**
 * Pasted text ("AAPL, msft NVDA") or a CSV export. A CSV with a Symbol/Ticker header
 * uses that column, so broker exports with quantities and prices work as-is.
 */
export function parseTickers(text: string): ParsedTickers {
  const lines = text.split(/\r?\n/).filter((l) => l.trim());
  const header = lines[0] ? splitCsvLine(lines[0]) : [];
  const column = header.findIndex((h) => HEADER.test(h));
  const tokens =
    column >= 0 && header.length > 1
      ? lines.slice(1).map((l) => splitCsvLine(l)[column] ?? "")
      : text.split(/[\s,;]+/);
  const tickers: string[] = [];
  const rejected: string[] = [];
  for (const raw of tokens) {
    const t = raw.trim().replace(/^\$/, "").toUpperCase();
    if (!t) continue;
    if (!TICKER.test(t)) {
      if (!rejected.includes(raw.trim())) rejected.push(raw.trim());
    } else if (!tickers.includes(t)) tickers.push(t);
  }
  return { tickers: tickers.slice(0, MAX_TICKERS), rejected };
}
