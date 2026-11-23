// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Setup presets (03-architecture §4.2) and the wording the wizard shows per provider.
 * Pure data + helpers so they can be unit-tested without rendering.
 */

export type PresetId = "zero" | "starter" | "max" | "paid";

export const FEATURES = [
  "Live quotes",
  "Fundamentals",
  "News",
  "Sentiment",
  "Graph",
  "Copilot",
] as const;
export type Feature = (typeof FEATURES)[number];

export interface Preset {
  id: PresetId;
  name: string;
  blurb: string;
  /** Providers this preset sets up, in the order the wizard lists them. */
  providers: readonly string[];
  features: readonly Feature[];
  recommended?: boolean;
}

export const PRESETS: readonly Preset[] = [
  {
    id: "zero",
    name: "Zero keys",
    blurb: "Demo prices plus real SEC filings and fundamentals for any US company.",
    providers: ["sec_edgar"],
    features: ["Fundamentals", "Graph"],
  },
  {
    id: "starter",
    name: "Free starter",
    blurb: "Real-time quotes for your watchlist, daily history, fundamentals, news and macro.",
    providers: ["finnhub", "fmp", "alpaca", "fred", "sec_edgar"],
    features: ["Live quotes", "Fundamentals", "News", "Sentiment", "Graph"],
    recommended: true,
  },
  {
    id: "max",
    name: "Free max",
    blurb: "Everything in starter plus longer history, more news and a local Copilot.",
    providers: [
      "finnhub",
      "fmp",
      "alpaca",
      "fred",
      "sec_edgar",
      "tiingo",
      "marketaux",
      "reddit",
      "ollama",
    ],
    features: FEATURES,
  },
  {
    id: "paid",
    name: "I have paid keys",
    blurb: "Use paid plans (Polygon, FMP and others) as primary sources; free ones fill gaps.",
    providers: [
      "polygon",
      "fmp",
      "tiingo",
      "alphavantage",
      "finnhub",
      "alpaca",
      "fred",
      "sec_edgar",
    ],
    features: ["Live quotes", "Fundamentals", "News", "Sentiment", "Graph"],
  },
];

export function presetById(id: string | undefined): Preset {
  return PRESETS.find((p) => p.id === id) ?? (PRESETS[1] as Preset);
}

/** What each built-in provider adds, in plain words (shown on its wizard row). */
export const UNLOCKS: Record<string, string> = {
  sec_edgar: "Filings, 10+ years of fundamentals, insider trades and 13F holdings — no key needed.",
  finnhub: "Real-time quotes over WebSocket, company news and earnings dates.",
  fmp: "Standardized financial statements, profiles and ratios.",
  alpaca: "Real-time IEX quotes and bars, plus the Benzinga news feed.",
  fred: "Macro series: rates, inflation, employment and more.",
  tiingo: "30+ years of daily prices and a news feed.",
  polygon: "Daily and intraday history; paid plans add real-time data.",
  alphavantage: "Daily prices, fundamentals and news with sentiment.",
};

const WINDOW_LABEL: Record<string, string> = {
  second: "s",
  minute: "min",
  hour: "hour",
  day: "day",
  month: "month",
};

/** "30 calls/s · 60 calls/min", from the provider's declared limits. */
export function formatLimits(limits: readonly { calls: number; window: string }[]): string {
  return limits
    .map((l) => `${l.calls.toLocaleString("en-US")} calls/${WINDOW_LABEL[l.window] ?? l.window}`)
    .join(" · ");
}

interface ProviderLike {
  id: string;
  requires_key: boolean;
  state: string;
}

/** Providers of a preset that are installed, in preset order; the rest aren't built yet. */
export function presetProviders<P extends ProviderLike>(
  preset: Preset,
  installed: readonly P[],
): { rows: P[]; unavailable: string[] } {
  const byId = new Map(installed.map((p) => [p.id, p]));
  const rows: P[] = [];
  const unavailable: string[] = [];
  for (const id of preset.providers) {
    const p = byId.get(id);
    if (p) rows.push(p);
    else unavailable.push(id);
  }
  return { rows, unavailable };
}

/** Sign-ups still needed for a preset: keyed providers that aren't set up yet. */
export function signupsNeeded(preset: Preset, installed: readonly ProviderLike[]): number {
  return presetProviders(preset, installed).rows.filter(
    (p) => p.requires_key && p.state !== "ready",
  ).length;
}

/** "3 free signups, ~5 min" / "No signups" (about 90 s per signup); paid: "2 keys to add". */
export function signupLabel(count: number, paid = false): string {
  if (count === 0) return paid ? "No keys to add" : "No signups";
  if (paid) return `${count} key${count === 1 ? "" : "s"} to add`;
  const minutes = Math.max(2, Math.round(count * 1.5));
  return `${count} free signup${count === 1 ? "" : "s"}, ~${minutes} min`;
}

/** Names for preset providers whose plugins haven't shipped yet. */
export const UPCOMING_NAMES: Record<string, string> = {
  marketaux: "Marketaux",
  reddit: "Reddit",
  ollama: "Ollama",
};
