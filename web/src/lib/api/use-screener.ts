// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type FieldMeta = Schemas["FieldMetaOut"];
export type ScreenRow = Schemas["ScreenRowOut"];
export type ScreenerRunOut = Schemas["ScreenerRunOut"];
export type Preset = Schemas["PresetOut"];

export interface FilterChip {
  field: string;
  op: string;
  value: number;
}

export interface ScreenRequest {
  query?: string;
  chips?: FilterChip[];
  universe?: string;
  sort_by?: string;
  sort_desc?: boolean;
  limit?: number;
  offset?: number;
}

/** Available screener fields (SC-1). */
export function useScreenerFields() {
  return useQuery({
    queryKey: ["screener", "fields"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/screener/fields");
      if (error || !data) throw new Error("screener/fields request failed");
      return data;
    },
    staleTime: Infinity,
  });
}

/** Built-in screen presets (SC-5). */
export function useScreenerPresets() {
  return useQuery({
    queryKey: ["screener", "presets"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/screener/presets");
      if (error || !data) throw new Error("screener/presets request failed");
      return data;
    },
    staleTime: Infinity,
  });
}

/** Run a screen (SC-2..SC-4) — returns a mutation so callers control execution. */
export function useRunScreen() {
  return useMutation({
    mutationFn: async (req: ScreenRequest) => {
      const { data, error } = await api.POST("/api/v1/screener/run", {
        body: {
          query: req.query ?? "",
          chips: (req.chips ?? []) as unknown as Array<Record<string, unknown>>,
          universe: req.universe ?? "all",
          sort_by: req.sort_by ?? "cerno_score",
          sort_desc: req.sort_desc ?? true,
          limit: req.limit ?? 500,
          offset: req.offset ?? 0,
        },
      });
      if (error || !data) throw new Error("screener/run request failed");
      return data;
    },
  });
}
