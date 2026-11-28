// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type FactorPageData = Schemas["FactorPageOut"];
export type FactorData = Schemas["FactorOut"];
export type SubMetricData = Schemas["SubMetricOut"];

/** Factor scores for a ticker (P2-03, EQ-100). */
export function useFactors(symbol: string) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["factors", sym],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/factors/{symbol}", {
        params: { path: { symbol: sym } },
      });
      if (error || !data) throw new Error("factors request failed");
      return data;
    },
    staleTime: 60 * 60_000,
    retry: 1,
  });
}
