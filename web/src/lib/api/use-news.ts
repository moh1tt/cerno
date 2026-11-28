// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type NewsItem = Schemas["NewsItemOut"];
export type NewsFeed = Schemas["NewsFeedOut"];

/** News for a single ticker, newest first. */
export function useTickerNews(symbol: string, { limit = 50 }: { limit?: number } = {}) {
  return useQuery({
    queryKey: ["news", "ticker", symbol.toUpperCase(), limit],
    queryFn: async (): Promise<NewsFeed> => {
      const { data, error } = await api.GET("/api/v1/news/{symbol}", {
        params: { path: { symbol: symbol.toUpperCase() }, query: { limit } },
      });
      if (error || !data) throw new Error("news request failed");
      return data.data;
    },
    staleTime: 5 * 60_000, // 5 min
    retry: 1,
  });
}

/** Combined news feed for a set of symbols (watchlist / research page). */
export function useNewsFeed(symbols: string[], { limit = 100 }: { limit?: number } = {}) {
  return useQuery({
    queryKey: ["news", "feed", symbols.slice().sort().join(","), limit],
    enabled: symbols.length > 0,
    queryFn: async (): Promise<NewsFeed> => {
      const { data, error } = await api.GET("/api/v1/news", {
        params: { query: { symbols: symbols.join(","), limit } },
      });
      if (error || !data) throw new Error("news feed request failed");
      return data.data;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
}
