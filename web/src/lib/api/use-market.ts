// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type MarketStatus = Schemas["MarketStatusOut"];
export type QuoteFeed = Schemas["FeedStatusOut"];

/** NYSE session state from the server's calendar (holidays, early closes; MD-24). */
export function useMarketStatus() {
  return useQuery({
    queryKey: ["market-status"],
    queryFn: async (): Promise<MarketStatus> => {
      const { data, error } = await api.GET("/api/v1/market/status");
      if (error || !data) throw new Error("market status request failed");
      return data.data;
    },
    // Refetch when the state changes, and at least every 5 minutes.
    refetchInterval: (query) => {
      const next = query.state.data ? Date.parse(query.state.data.next_change) - Date.now() : 0;
      return Math.min(5 * 60_000, Math.max(5_000, next + 1_000));
    },
    retry: 1,
  });
}

/** What the quote feed is doing: streaming, polling, demo or off (status bar, MD-23). */
export function useQuoteFeed() {
  return useQuery({
    queryKey: ["quote-feed"],
    queryFn: async (): Promise<QuoteFeed> => {
      const { data, error } = await api.GET("/api/v1/quotes/status");
      if (error || !data) throw new Error("quote feed request failed");
      return data.data;
    },
    refetchInterval: 5_000, // local and cheap; picks up a new subscription quickly
    retry: 1,
  });
}
