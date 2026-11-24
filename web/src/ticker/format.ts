// SPDX-License-Identifier: AGPL-3.0-or-later
import { formatCompact, formatNumber } from "@cerno/ui";

import type { MetricDef } from "../lib/api/use-security";
import type { ChartBar, Tf } from "../lib/live/bars";

export const NEW_YORK = "America/New_York";

/** A metric value in its registry unit ("—" when unknown). */
export function formatStat(value: number | null | undefined, unit: MetricDef["unit"]): string {
  if (value == null || Number.isNaN(value)) return "—";
  switch (unit) {
    case "usd":
      return `$${formatCompact(value, 2)}`;
    case "price":
      return `$${formatNumber(value, 2)}`;
    case "ratio":
      return `${formatNumber(value, 1)}×`;
    case "fraction":
      return `${formatNumber(value * 100, 2)}%`;
    case "shares":
      return formatCompact(value, 2);
    default:
      return formatNumber(value, 2);
  }
}

export type RangeId = "1D" | "5D" | "1M" | "6M" | "YTD" | "1Y" | "5Y" | "Max";

export interface Range {
  id: RangeId;
  tf: Tf;
  /** Start date for the request (ISO); undefined: the server's default span for `tf`. */
  from: (today: Date) => string | undefined;
  /** Intraday ranges keep only the latest N New York sessions of what comes back. */
  sessions?: number;
}

function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function back(today: Date, months: number): string {
  const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()));
  d.setUTCMonth(d.getUTCMonth() - months);
  return iso(d);
}

/** EQ-1 ranges. 1Y uses the server default, the same request ⌘K prefetches. */
export const RANGES: readonly Range[] = [
  { id: "1D", tf: "1m", from: () => undefined, sessions: 1 },
  { id: "5D", tf: "5m", from: () => undefined, sessions: 5 },
  { id: "1M", tf: "1d", from: (t) => back(t, 1) },
  { id: "6M", tf: "1d", from: (t) => back(t, 6) },
  { id: "YTD", tf: "1d", from: (t) => `${t.getUTCFullYear()}-01-01` },
  { id: "1Y", tf: "1d", from: () => undefined },
  { id: "5Y", tf: "1w", from: (t) => back(t, 60) },
  { id: "Max", tf: "1M", from: () => "1970-01-01" },
];

const dayKey = new Intl.DateTimeFormat("en-CA", { timeZone: NEW_YORK });

/** New York calendar date of an instant, e.g. "2026-11-20". */
export function nyDate(ms: number): string {
  return dayKey.format(ms);
}

/** Bars from the latest `n` New York sessions. */
export function lastSessions(bars: readonly ChartBar[], n: number): ChartBar[] {
  const days: string[] = [];
  for (let i = bars.length - 1; i >= 0 && days.length <= n; i--) {
    const bar = bars[i];
    if (!bar) break;
    const d = nyDate(bar.t);
    if (days.at(-1) !== d) days.push(d);
  }
  const cutoff = days[n]; // the newest session to drop
  if (cutoff === undefined) return [...bars];
  return bars.filter((b) => nyDate(b.t) > cutoff);
}

/** Index of the bar whose period contains `t` (the latest bar starting at or before it). */
export function barAt(bars: readonly ChartBar[], t: number): number {
  let lo = 0;
  let hi = bars.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if ((bars[mid]?.t ?? Infinity) <= t) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}
