// SPDX-License-Identifier: AGPL-3.0-or-later
/** Chart tab settings (EQ-10..14): intervals, chart types, the indicator catalogue and the
 * persisted choice. Kept apart from the chart so route validation stays light. */
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import type { Tf } from "../lib/live/bars";

export const MAX_INDICATORS = 6;
export const MAX_COMPARE = 5;

export interface Interval {
  tf: Tf;
  label: string;
  /** Request start, months back (undefined: the server's default span for `tf`). */
  months?: number;
  /** Months shown when the chart opens (undefined: everything loaded). */
  window?: number;
}

/** Keys `1`-`7` pick these (EQ-14). */
export const INTERVALS: readonly Interval[] = [
  { tf: "1m", label: "1m" },
  { tf: "5m", label: "5m" },
  { tf: "15m", label: "15m" },
  { tf: "1h", label: "1h" },
  { tf: "1d", label: "1D", months: 36, window: 12 },
  { tf: "1w", label: "1W", months: 180, window: 60 },
  { tf: "1M", label: "1M", months: 600 },
];

export function isTf(value: unknown): value is Tf {
  return INTERVALS.some((i) => i.tf === value);
}

export const CHART_TYPES = [
  { id: "candles", label: "Candles" },
  { id: "bars", label: "Bars" },
  { id: "line", label: "Line" },
  { id: "area", label: "Area" },
  { id: "heikin", label: "Heikin-Ashi" },
] as const;

export type ChartType = (typeof CHART_TYPES)[number]["id"];

export function isChartType(value: unknown): value is ChartType {
  return CHART_TYPES.some((t) => t.id === value);
}

export type Placement = "price" | "pane";

export interface IndicatorDef {
  kind: string;
  label: string;
  /** Metric registry id for the ⓘ tooltip. */
  metric: string;
  placement: Placement;
  /** Spec added from the menu. */
  spec: string;
  /** Parameter names, in spec order, for the editor. */
  params: readonly string[];
}

export const INDICATORS: readonly IndicatorDef[] = [
  {
    kind: "sma",
    label: "SMA",
    metric: "sma",
    placement: "price",
    spec: "sma:50",
    params: ["Period"],
  },
  {
    kind: "ema",
    label: "EMA",
    metric: "ema",
    placement: "price",
    spec: "ema:20",
    params: ["Period"],
  },
  {
    kind: "bb",
    label: "Bollinger",
    metric: "bollinger",
    placement: "price",
    spec: "bb:20:2",
    params: ["Period", "Std devs"],
  },
  { kind: "vwap", label: "VWAP", metric: "vwap", placement: "price", spec: "vwap", params: [] },
  {
    kind: "vp",
    label: "Volume profile",
    metric: "volume_profile",
    placement: "price",
    spec: "vp:24",
    params: ["Bins"],
  },
  {
    kind: "rsi",
    label: "RSI",
    metric: "rsi",
    placement: "pane",
    spec: "rsi:14",
    params: ["Period"],
  },
  {
    kind: "macd",
    label: "MACD",
    metric: "macd",
    placement: "pane",
    spec: "macd:12:26:9",
    params: ["Fast", "Slow", "Signal"],
  },
  {
    kind: "atr",
    label: "ATR",
    metric: "atr",
    placement: "pane",
    spec: "atr:14",
    params: ["Period"],
  },
  { kind: "obv", label: "OBV", metric: "obv", placement: "pane", spec: "obv", params: [] },
];

export function indicatorDef(spec: string): IndicatorDef | undefined {
  const kind = spec.split(":")[0];
  return INDICATORS.find((d) => d.kind === kind);
}

/** `sma:50` → "SMA 50"; `bb:20:2` → "Bollinger 20, 2". */
export function indicatorLabel(spec: string): string {
  const [, ...params] = spec.split(":");
  const def = indicatorDef(spec);
  return [def?.label ?? spec, params.filter(Boolean).join(", ")].filter(Boolean).join(" ");
}

/** The server's canonical form, defaults filled in: `bb` → `bb:20:2`, `sma:050` → `sma:50`.
 * Undefined for an unknown kind or a parameter that isn't a number. */
export function canonical(raw: string): string | undefined {
  const parts = raw.trim().toLowerCase().split(":");
  const def = indicatorDef(parts[0] ?? "");
  if (!def) return undefined;
  const defaults = def.spec.split(":").slice(1);
  if (parts.length - 1 > defaults.length) return undefined;
  const params: string[] = [];
  for (const [i, d] of defaults.entries()) {
    const given = parts[i + 1];
    const value = given ? Number(given) : Number(d);
    if (!Number.isFinite(value)) return undefined;
    params.push(String(value));
  }
  return [def.kind, ...params].join(":");
}

/** Known specs only, canonical, without duplicates, at most `MAX_INDICATORS`. */
export function cleanIndicators(specs: readonly string[]): string[] {
  const out: string[] = [];
  for (const raw of specs) {
    const spec = canonical(raw);
    if (spec && !out.includes(spec)) out.push(spec);
  }
  return out.slice(0, MAX_INDICATORS);
}

export function cleanSymbols(symbols: readonly string[], own?: string): string[] {
  const out: string[] = [];
  for (const raw of symbols) {
    const s = raw.trim().toUpperCase();
    if (/^[A-Z0-9][A-Z0-9.-]{0,9}$/.test(s) && s !== own?.toUpperCase() && !out.includes(s))
      out.push(s);
  }
  return out.slice(0, MAX_COMPARE);
}

/** What the Chart tab shows; lives in the URL so evidence links can set it up. */
export interface ChartView {
  tf: Tf;
  type: ChartType;
  ind: string[];
  cmp: string[];
  /** Months shown on open (evidence links); default: the interval's window. */
  win?: number | undefined;
}

interface ChartPrefs {
  tf: Tf;
  type: ChartType;
  indicators: string[];
  volume: boolean;
  set: (patch: Partial<Omit<ChartPrefs, "set">>) => void;
}

/** The last chart setup, reused on the next ticker (a viewing convenience, per browser). */
export const useChartPrefs = create<ChartPrefs>()(
  persist(
    (set) => ({
      tf: "1d",
      type: "candles",
      indicators: ["sma:50", "sma:200"],
      volume: true,
      set: (patch) => set(patch),
    }),
    {
      name: "cerno.chart",
      storage: createJSONStorage(() => localStorage),
      partialize: ({ tf, type, indicators, volume }) => ({ tf, type, indicators, volume }),
    },
  ),
);
