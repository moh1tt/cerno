// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type PeersData = Schemas["PeersOut"];
export type PeerRow = Schemas["PeerOut"];
export type PeerPct = Schemas["PctOut"];

/** Comparable-table peer set for a ticker (EQ-90, EQ-91). */
export function usePeers(symbol: string, extra: string[], exclude: string[]) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["peers", sym, extra.join(","), exclude.join(",")],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/peers/{symbol}", {
        params: {
          path: { symbol: sym },
          query: {
            extra: extra.length ? extra.join(",") : null,
            exclude: exclude.length ? exclude.join(",") : null,
          },
        },
      });
      if (error || !data) throw new Error("peers request failed");
      return data;
    },
    staleTime: 10 * 60_000,
    retry: 1,
  });
}
