// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Live quotes (MD-20..23; CLAUDE.md rule 9). `useQuote` seeds from `GET /api/v1/quotes`, then
 * follows `q:SYMBOL` on the shared socket; every component showing a symbol reads the same
 * store entry, so one subscription serves them all.
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { create } from "zustand";

import { api, type Schemas } from "../api/client";
import { live } from "../ws/socket";

export type Quote = Schemas["QuoteOut"];

/** Keep the newer of two quotes (ticks can arrive after a slower REST seed). */
export function newerQuote(current: Quote | undefined, next: Quote): Quote {
  if (!current) return next;
  return Date.parse(next.ts) >= Date.parse(current.ts) ? next : current;
}

interface QuoteStore {
  quotes: Record<string, Quote>;
  put: (quote: Quote) => void;
}

export const useQuoteStore = create<QuoteStore>((set) => ({
  quotes: {},
  put: (quote) =>
    set((s) => {
      const merged = newerQuote(s.quotes[quote.symbol], quote);
      return merged === s.quotes[quote.symbol]
        ? s
        : { quotes: { ...s.quotes, [quote.symbol]: merged } };
    }),
}));

function isQuote(data: unknown): data is Quote {
  return (
    typeof data === "object" &&
    data !== null &&
    typeof (data as Quote).symbol === "string" &&
    typeof (data as Quote).last === "number"
  );
}

/** The live quote for `symbol` (undefined until known). */
export function useQuote(symbol: string | undefined) {
  const sym = symbol?.trim().toUpperCase() || undefined;
  const quote = useQuoteStore((s) => (sym ? s.quotes[sym] : undefined));
  const put = useQuoteStore((s) => s.put);

  const seed = useQuery({
    queryKey: ["quote", sym],
    enabled: Boolean(sym),
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/quotes", {
        params: { query: { symbols: sym ?? "" } },
      });
      if (error || !data) throw new Error("quote request failed");
      for (const q of data.data) put(q);
      return data.meta;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });

  useEffect(() => {
    if (!sym) return;
    return live.subscribe(`q:${sym}`, (data) => {
      if (isQuote(data)) put(data);
    });
  }, [sym, put]);

  return {
    quote,
    meta: seed.data,
    isLoading: !quote && seed.isLoading,
    isError: !quote && seed.isError,
    /** Requested, answered, and no provider knows this symbol. */
    isMissing: !quote && seed.isSuccess,
  };
}

/**
 * Seed the store for a short list (search results) in one request. No subscription: only
 * symbols a view follows with `useQuote` stream, so browsing results costs no feed slots.
 */
export function useQuoteBatch(symbols: string[]) {
  const put = useQuoteStore((s) => s.put);
  const wanted = [...new Set(symbols.map((s) => s.toUpperCase()))].slice(0, 20);
  return useQuery({
    queryKey: ["quote-batch", wanted.join(",")],
    enabled: wanted.length > 0,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/quotes", {
        params: { query: { symbols: wanted.join(",") } },
      });
      if (error || !data) throw new Error("quote request failed");
      for (const q of data.data) put(q);
      return data.data.length;
    },
    staleTime: 60_000,
    retry: false,
  });
}
