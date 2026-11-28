// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type GraphNode = Schemas["GraphNodeSchema"];
export type GraphEdge = Schemas["GraphEdgeSchema"];
export type EgoGraph = Schemas["EgoGraphSchema"];
export type EvidenceItem = Schemas["EvidenceSchema"];
export type TableRow = Schemas["TableRowSchema"];
export type GraphStats = Schemas["GraphStatsOut"];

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
