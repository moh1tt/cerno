// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type GraphNode = Schemas["GraphNodeSchema"];
export type GraphEdge = Schemas["GraphEdgeSchema"];
export type EgoGraph = Schemas["EgoGraphSchema"];
export type EvidenceItem = Schemas["EvidenceSchema"];
export type TableRow = Schemas["TableRowSchema"];
export type GraphStats = Schemas["GraphStatsOut"];
export type FullGraph = Schemas["FullGraphSchema"];

export function useFullGraph() {
  return useQuery({
    queryKey: ["graph", "full"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/full");
      if (error || !data) throw new Error("graph/full failed");
      return data.data as FullGraph;
    },
    staleTime: 60_000,
  });
}

export function useGraphStats() {
  return useQuery({
    queryKey: ["graph", "stats"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/stats");
      if (error || !data) throw new Error("graph/stats failed");
      return data.data;
    },
    staleTime: 60_000,
  });
}

export function useEntitySearch(q: string) {
  return useQuery({
    queryKey: ["graph", "search", q],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/search", {
        params: { query: { q, limit: 10 } },
      });
      if (error || !data) throw new Error("graph/search failed");
      return data.data.entities;
    },
    enabled: q.trim().length > 0,
    staleTime: 30_000,
  });
}

export function useEgoGraph(
  tickerOrId: string,
  direction: "both" | "upstream" | "downstream" = "both",
  types?: string,
) {
  return useQuery({
    queryKey: ["graph", "ego", tickerOrId, direction, types ?? ""],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/ego/{ticker_or_id}", {
        params: {
          path: { ticker_or_id: tickerOrId },
          query: { direction, types: types ?? "" },
        },
      });
      if (error || !data) throw new Error(`graph/ego/${tickerOrId} failed`);
      return data.data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 60_000,
  });
}

export function useGraphTable(
  tickerOrId: string,
  sortBy = "confidence",
  sortDesc = true,
) {
  return useQuery({
    queryKey: ["graph", "table", tickerOrId, sortBy, sortDesc],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/table/{ticker_or_id}", {
        params: {
          path: { ticker_or_id: tickerOrId },
          query: { sort_by: sortBy, sort_desc: sortDesc },
        },
      });
      if (error || !data) throw new Error(`graph/table/${tickerOrId} failed`);
      return data.data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 60_000,
  });
}

export function useGraphExposure(tickerOrId: string) {
  return useQuery({
    queryKey: ["graph", "exposure", tickerOrId],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/exposure/{ticker_or_id}", {
        params: { path: { ticker_or_id: tickerOrId } },
      });
      if (error || !data) throw new Error(`graph/exposure/${tickerOrId} failed`);
      return data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 300_000,
  });
}

export function useSimulateShock(
  tickerOrId: string,
  shockPct: number,
  lookbackDays = 5,
) {
  return useQuery({
    queryKey: ["graph", "shock", tickerOrId, shockPct, lookbackDays],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/shock/{ticker_or_id}", {
        params: {
          path: { ticker_or_id: tickerOrId },
          query: { shock_pct: shockPct, lookback_days: lookbackDays },
        },
      });
      if (error || !data) throw new Error(`graph/shock/${tickerOrId} failed`);
      return data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 60_000,
  });
}

export function useGraphSankey(tickerOrId: string) {
  return useQuery({
    queryKey: ["graph", "sankey", tickerOrId],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/sankey/{ticker_or_id}", {
        params: { path: { ticker_or_id: tickerOrId } },
      });
      if (error || !data) throw new Error(`graph/sankey/${tickerOrId} failed`);
      return data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 300_000,
  });
}

export function useConcentrationFlags(tickerOrId: string) {
  return useQuery({
    queryKey: ["graph", "concentration", tickerOrId],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/concentration/{ticker_or_id}", {
        params: { path: { ticker_or_id: tickerOrId } },
      });
      if (error || !data) throw new Error(`graph/concentration/${tickerOrId} failed`);
      return data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 300_000,
  });
}

export function useLeadLag(tickerOrId: string, windowDays = 60) {
  return useQuery({
    queryKey: ["graph", "lead-lag", tickerOrId, windowDays],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/graph/lead-lag/{ticker_or_id}", {
        params: {
          path: { ticker_or_id: tickerOrId },
          query: { window_days: windowDays },
        },
      });
      if (error || !data) throw new Error(`graph/lead-lag/${tickerOrId} failed`);
      return data;
    },
    enabled: tickerOrId.trim().length > 0,
    staleTime: 300_000,
  });
}
