// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type Security = Schemas["SecurityOut"];
export type SecurityResult = Schemas["Envelope_SecurityOut_"];
export type MetricDef = Schemas["MetricOut"];

/** The server knows no listing for this symbol (404), as opposed to a failed request. */
export class UnknownSymbolError extends Error {
  constructor(readonly symbol: string) {
    super(`Unknown symbol ${symbol}`);
  }
}

/** Identity, profile and key stats; the first open of a ticker adds it (P1-06). */
export function useSecurity(symbol: string) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["security", sym],
    queryFn: async (): Promise<SecurityResult> => {
      const { data, error, response } = await api.GET("/api/v1/securities/{symbol}", {
        params: { path: { symbol: sym } },
      });
      if (response.status === 404) throw new UnknownSymbolError(sym);
      if (error || !data) throw new Error("security request failed");
      return data;
    },
    staleTime: 5 * 60_000,
    retry: (count, err) => !(err instanceof UnknownSymbolError) && count < 1,
  });
}

/** Metric registry by id, for ⓘ definitions (methodology §10). Fetched once. */
export function useMetrics() {
  return useQuery({
    queryKey: ["metrics"],
    queryFn: async (): Promise<Record<string, MetricDef>> => {
      const { data, error } = await api.GET("/api/v1/metrics");
      if (error || !data) throw new Error("metrics request failed");
      return Object.fromEntries(data.data.map((m) => [m.id, m]));
    },
    staleTime: Infinity,
    retry: 1,
  });
}

export type Snapshot = Schemas["SnapshotOut"];
export type Insight = Schemas["InsightOut"];
export type SnapshotResult = Schemas["Envelope_SnapshotOut_"];

/** Cerno Snapshot (EQ-2): up to three deterministic insights with evidence links. Asked
 * for after the security loads, so the first open fetches prices and filings once. */
export function useSnapshot(symbol: string, enabled = true) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["snapshot", sym],
    enabled,
    queryFn: async (): Promise<SnapshotResult> => {
      const { data, error } = await api.GET("/api/v1/securities/{symbol}/snapshot", {
        params: { path: { symbol: sym } },
      });
      if (error || !data) throw new Error("snapshot request failed");
      return data;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
}
