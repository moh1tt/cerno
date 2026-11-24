// SPDX-License-Identifier: AGPL-3.0-or-later
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type Statement = Schemas["Statement"];
export type View = Schemas["View"];
export type Basis = Schemas["Basis"];
export type FundamentalsTable = Schemas["FundamentalsTable"];
export type FundamentalRow = Schemas["FundamentalRow"];
export type FundamentalCell = Schemas["FundamentalCell"];

/** One standardized statement with YoY and common-size per cell (EQ-20..23). */
export function useFundamentals(
  symbol: string,
  statement: Statement,
  period: View,
  basis: Basis,
  limit = 10,
) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["fundamentals", sym, statement, period, basis, limit],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/fundamentals/{symbol}", {
        params: { path: { symbol: sym }, query: { statement, period, basis, limit } },
      });
      if (error || !data) throw new Error("fundamentals request failed");
      return data;
    },
    staleTime: 15 * 60_000,
    retry: 1,
    placeholderData: keepPreviousData,
  });
}

/** Download URL for the same statement (EQ-24); served by the API, never built client-side. */
export function exportUrl(
  symbol: string,
  statement: Statement,
  period: View,
  basis: Basis,
  format: "csv" | "xlsx",
  limit = 10,
): string {
  const q = new URLSearchParams({
    statement,
    period,
    basis,
    format,
    limit: String(limit),
  });
  return `/api/v1/fundamentals/${encodeURIComponent(symbol.toUpperCase())}/export?${q}`;
}
