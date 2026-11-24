// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type Valuation = Schemas["ValuationOut"];
export type Multiple = Schemas["MultipleOut"];
export type DcfDefaults = Schemas["DcfOut"];

/** Multiples history and DCF defaults (EQ-30, EQ-32, EQ-33). */
export function useValuation(symbol: string) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["valuation", sym],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/valuation/{symbol}", {
        params: { path: { symbol: sym } },
      });
      if (error || !data) throw new Error("valuation request failed");
      return data;
    },
    staleTime: 15 * 60_000,
    retry: 1,
  });
}
