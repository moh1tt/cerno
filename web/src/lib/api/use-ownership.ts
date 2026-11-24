// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type Insiders = Schemas["InsidersOut"];
export type InsiderTrade = Schemas["InsiderOut"];
export type InsiderMonth = Schemas["MonthOut"];

/** Insider transactions, monthly net buying and cluster buys (EQ-71). */
export function useInsiders(symbol: string) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["insiders", sym],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/ownership/{symbol}/insiders", {
        params: { path: { symbol: sym } },
      });
      if (error || !data) throw new Error("insiders request failed");
      return data;
    },
    staleTime: 30 * 60_000,
    retry: 1,
  });
}

export type Institutions = Schemas["InstitutionsOut"];
export type InstitutionalHolder = Schemas["HolderOut"];
export type InstitutionsQuarter = Schemas["QuarterOut"];

/** Top 13F holders, quarter-over-quarter changes and the ownership trend (EQ-70). */
export function useInstitutions(symbol: string) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["institutions", sym],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/ownership/{symbol}/institutions", {
        params: { path: { symbol: sym } },
      });
      if (error || !data) throw new Error("institutions request failed");
      return data;
    },
    staleTime: 60 * 60_000,
    retry: 1,
  });
}
