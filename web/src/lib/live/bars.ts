// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Price history for charts (MD-30..33). Daily/weekly/monthly bars come from `/bars/{symbol}`,
 * intraday ones from `/bars/{symbol}/intraday`; intraday series also follow `b1m:SYMBOL`, so
 * the newest bar moves with each tick (CLAUDE.md rule 9: no component opens a socket).
 */
import {
  type QueryClient,
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";

import { api, type Schemas } from "../api/client";
import { live } from "../ws/socket";

export type DailyTf = "1d" | "1w" | "1M";
export type IntradayTf = "1m" | "5m" | "15m" | "1h";
export type Tf = DailyTf | IntradayTf;
export type Adjust = "raw" | "split" | "total";

export interface ChartBar {
  /** Epoch milliseconds (UTC) of the bar's start; daily bars: the session date at 00:00 UTC. */
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

export type BarEvent = Schemas["BarEvent"];

export interface BarsResult {
  bars: ChartBar[];
  /** Splits and dividends in the range (daily series only). */
  events: BarEvent[];
  meta: Schemas["Meta"];
  /** Intraday from demo's replay (not stored); daily: history reaches the provider's start. */
  complete: boolean;
}

const MINUTES: Record<IntradayTf, number> = { "1m": 1, "5m": 5, "15m": 15, "1h": 60 };

export function isIntraday(tf: Tf): tf is IntradayTf {
  return tf in MINUTES;
}

interface LiveMinute {
  t: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

function isLiveMinute(data: unknown): data is LiveMinute {
  return typeof data === "object" && data !== null && typeof (data as LiveMinute).c === "number";
}

/**
 * Fold the live minute into a series of `tf` bars (oldest first). The minute updates the bar
 * it falls in, or starts a new one aligned to the last bar's grid; volume is exact for 1m and
 * left to the next refetch for longer bars (the minute's volume is a running total).
 */
export function mergeLiveMinute(bars: ChartBar[], minute: LiveMinute, tf: IntradayTf): ChartBar[] {
  const t = Date.parse(minute.t);
  const size = MINUTES[tf] * 60_000;
  const last = bars.at(-1);
  if (!last) return [{ t, o: minute.o, h: minute.h, l: minute.l, c: minute.c, v: minute.v }];
  if (t < last.t) return bars;
  if (t < last.t + size) {
    const merged: ChartBar = {
      ...last,
      h: Math.max(last.h, minute.h),
      l: Math.min(last.l, minute.l),
      c: minute.c,
      v: tf === "1m" ? minute.v : last.v,
    };
    return [...bars.slice(0, -1), merged];
  }
  const start = last.t + Math.floor((t - last.t) / size) * size;
  return [...bars, { t: start, o: minute.o, h: minute.h, l: minute.l, c: minute.c, v: minute.v }];
}

async function fetchBars(
  symbol: string,
  tf: Tf,
  adjust: Adjust,
  from?: string,
): Promise<BarsResult> {
  if (isIntraday(tf)) {
    const { data, error } = await api.GET("/api/v1/bars/{symbol}/intraday", {
      params: { path: { symbol }, query: { tf, adjust, ...(from ? { from } : {}) } },
    });
    if (error || !data) throw new Error("intraday bars request failed");
    return {
      bars: data.data.bars.map((b) => ({
        t: Date.parse(b.t),
        o: b.o,
        h: b.h,
        l: b.l,
        c: b.c,
        v: b.v,
      })),
      meta: data.meta ?? { delayed: false },
      complete: !data.data.stored,
      events: [],
    };
  }
  const { data, error } = await api.GET("/api/v1/bars/{symbol}", {
    params: { path: { symbol }, query: { tf, adjust, ...(from ? { from } : {}) } },
  });
  if (error || !data) throw new Error("bars request failed");
  return {
    bars: data.data.bars.map((b) => ({
      t: Date.parse(`${b.t}T00:00:00Z`),
      o: b.o,
      h: b.h,
      l: b.l,
      c: b.c,
      v: b.v,
    })),
    meta: data.meta ?? { delayed: false },
    complete: data.data.history_complete,
    events: data.data.events ?? [],
  };
}

function barsKey(symbol: string | undefined, tf: Tf, adjust: Adjust, from?: string) {
  return ["bars", symbol, tf, adjust, from ?? null] as const;
}

function applyMinute(
  client: QueryClient,
  key: ReturnType<typeof barsKey>,
  minute: LiveMinute,
  tf: IntradayTf,
) {
  client.setQueryData<BarsResult>(key, (prev) =>
    prev ? { ...prev, bars: mergeLiveMinute(prev.bars, minute, tf) } : prev,
  );
}

/** Warm the cache for a chart about to open (⌘K highlight); a no-op while fresh. */
export function prefetchBars(
  client: QueryClient,
  symbol: string,
  tf: Tf,
  adjust: Adjust = "split",
) {
  const sym = symbol.trim().toUpperCase();
  return client.prefetchQuery({
    queryKey: barsKey(sym, tf, adjust),
    queryFn: () => fetchBars(sym, tf, adjust),
    staleTime: isIntraday(tf) ? 60_000 : 15 * 60_000,
  });
}

/** Bars for a chart; intraday series update live. */
export function useBars(
  symbol: string | undefined,
  tf: Tf,
  adjust: Adjust = "split",
  /** Start (ISO date, or date-time for intraday); default: the server's span for `tf`. */
  from?: string,
) {
  const sym = symbol?.trim().toUpperCase() || undefined;
  const client = useQueryClient();
  const query = useQuery({
    queryKey: barsKey(sym, tf, adjust, from),
    enabled: Boolean(sym),
    queryFn: () => fetchBars(sym ?? "", tf, adjust, from),
    staleTime: isIntraday(tf) ? 60_000 : 15 * 60_000,
    refetchInterval: isIntraday(tf) ? 60_000 : false,
    placeholderData: keepPreviousData, // switching ranges keeps the old series until the new
  });

  useEffect(() => {
    if (!sym || !isIntraday(tf)) return;
    return live.subscribe(`b1m:${sym}`, (data) => {
      if (isLiveMinute(data)) applyMinute(client, barsKey(sym, tf, adjust, from), data, tf);
    });
  }, [sym, tf, adjust, from, client]);

  return query;
}
