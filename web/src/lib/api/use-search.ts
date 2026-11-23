// SPDX-License-Identifier: AGPL-3.0-or-later
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, type Schemas } from "./client";

export type SearchHit = Schemas["SearchHitOut"];

/** `value`, once it has stopped changing for `ms`. */
export function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** Tickers, names, brand names and former tickers, best first (P1-05). */
export function useSecuritySearch(query: string, limit = 8) {
  const q = useDebounced(query.trim(), 60);
  const result = useQuery({
    queryKey: ["security-search", q, limit],
    enabled: q.length > 0,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/securities/search", {
        params: { query: { q, limit } },
      });
      if (error || !data) throw new Error("search request failed");
      return data;
    },
    staleTime: 60_000,
    placeholderData: keepPreviousData,
    retry: 1,
  });
  return {
    hits: q ? (result.data?.data ?? []) : [],
    meta: result.data?.meta,
    /** Results are for an older query (or none yet) while the latest is in flight. */
    pending: query.trim() !== q || result.isPlaceholderData || result.isFetching,
    isError: result.isError,
  };
}
