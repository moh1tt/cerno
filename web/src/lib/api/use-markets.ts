// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type HeatmapTile = Schemas["HeatmapTileOut"];
export type MoverData = Schemas["MoverOut"];
export type SectorPerfRow = Schemas["SectorPerfOut"];
export type RRGSectorData = Schemas["RRGSectorOut"];
export type BreadthData = Schemas["BreadthOut"];
export type FactorReturnSeries = Schemas["FactorReturnSeriesOut"];
export type MacroSeriesData = Schemas["MacroDashboardSeriesOut"];

/** Heatmap tiles for the treemap (SM-2). */
export function useHeatmap(period: "1d" | "1w" | "1m" | "3m" | "ytd" | "1y" = "1d") {
  return useQuery({
    queryKey: ["markets", "heatmap", period],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/markets/heatmap", {
        params: { query: { period } },
      });
      if (error || !data) throw new Error("heatmap request failed");
      return data;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
}

/** Top movers (SM-3). */
export function useMovers(kind: "gainers" | "losers" | "active" = "gainers", limit = 20) {
  return useQuery({
    queryKey: ["markets", "movers", kind, limit],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/markets/movers", {
        params: { query: { kind, limit } },
      });
      if (error || !data) throw new Error("movers request failed");
      return data;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
}

/** Market breadth indicators (SM-20). */
export function useBreadth() {
  return useQuery({
    queryKey: ["markets", "breadth"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/markets/breadth");
      if (error || !data) throw new Error("breadth request failed");
      return data;
    },
    staleTime: 60 * 60_000,
    retry: 1,
  });
}

/** Sector × periods performance matrix (SM-10). */
export function useSectorsPerformance() {
  return useQuery({
    queryKey: ["sectors", "performance"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/sectors/performance");
      if (error || !data) throw new Error("sector performance request failed");
      return data;
    },
    staleTime: 60 * 60_000,
    retry: 1,
  });
}

/** RRG data points per sector (SM-11). */
export function useSectorsRRG() {
  return useQuery({
    queryKey: ["sectors", "rrg"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/sectors/rrg");
      if (error || !data) throw new Error("RRG request failed");
      return data;
    },
    staleTime: 60 * 60_000,
    retry: 1,
  });
}

/** Factor long-short return series (SM-30). */
export function useFactorMonitor(days = 252) {
  return useQuery({
    queryKey: ["markets", "factor-monitor", days],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/markets/factor-monitor", {
        params: { query: { days } },
      });
      if (error || !data) throw new Error("factor monitor request failed");
      return data;
    },
    staleTime: 60 * 60_000,
    retry: 1,
  });
}

/** Macro dashboard: yield curve, inflation, employment, credit (SM-40/41). */
export function useMacroDashboard() {
  return useQuery({
    queryKey: ["macro", "dashboard"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/macro/dashboard");
      if (error || !data) throw new Error("macro dashboard request failed");
      return data;
    },
    staleTime: 4 * 60 * 60_000, // FRED updates ~4× daily
    retry: 1,
  });
}

/** Single FRED macro series (SM-40). */
export function useMacroSeries(seriesId: string) {
  return useQuery({
    queryKey: ["macro", "series", seriesId],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/macro/series/{series_id}", {
        params: { path: { series_id: seriesId } },
      });
      if (error || !data) throw new Error("macro series request failed");
      return data;
    },
    staleTime: 4 * 60 * 60_000,
    retry: 1,
  });
}
