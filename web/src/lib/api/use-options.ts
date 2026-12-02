// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api } from "./client";

export interface OptionContract {
  symbol: string;
  underlying: string;
  expiration: string; // ISO date
  strike: number;
  option_type: "call" | "put";
  last: number | null;
  bid: number | null;
  ask: number | null;
  mid: number | null;
  volume: number | null;
  open_interest: number | null;
  iv: number | null;
  delta: number | null;
  gamma: number | null;
  theta: number | null;
  vega: number | null;
  rho: number | null;
  itm: boolean | null;
  fetched_at: string;
  provider: string;
}

export interface IVCell {
  expiration: string;
  strike: number;
  option_type: string;
  iv: number;
  dte: number;
}

export interface IVSurface {
  underlying: string;
  spot: number | null;
  cells: IVCell[];
}

export interface ImpliedMove {
  underlying: string;
  expiry: string;
  event_date: string | null;
  straddle_mid: number;
  spot: number;
  implied_move_pct: number;
  one_sigma_low: number;
  one_sigma_high: number;
  fetched_at: string;
  provider: string;
}

export function useOptionsExpirations(symbol: string) {
  return useQuery({
    queryKey: ["options", "expirations", symbol.toUpperCase()],
    queryFn: async (): Promise<{ data: string[]; missing_capabilities: string[] }> => {
      const { data, error } = await api.GET("/api/v1/options/{symbol}/expirations", {
        params: { path: { symbol: symbol.toUpperCase() } },
      });
      if (error || !data) throw new Error("options expirations request failed");
      return {
        data: data.data as string[],
        missing_capabilities: data.meta?.missing_capabilities ?? [],
      };
    },
    staleTime: 10 * 60_000,
    retry: 1,
  });
}

export function useOptionsChain(
  symbol: string,
  expiration: string | null,
  optionType: "call" | "put" | "both" = "both",
) {
  return useQuery({
    queryKey: ["options", "chain", symbol.toUpperCase(), expiration, optionType],
    enabled: !!expiration,
    queryFn: async (): Promise<{
      data: OptionContract[];
      missing_capabilities: string[];
      provider: string | null;
    }> => {
      const { data, error } = await api.GET("/api/v1/options/{symbol}/chain", {
        params: {
          path: { symbol: symbol.toUpperCase() },
          query: { expiration: expiration ?? null, option_type: optionType },
        },
      });
      if (error || !data) throw new Error("options chain request failed");
      return {
        data: data.data as OptionContract[],
        missing_capabilities: data.meta?.missing_capabilities ?? [],
        provider: data.meta?.provider ?? null,
      };
    },
    staleTime: 2 * 60_000,
    retry: 1,
  });
}

export function useIVSurface(symbol: string) {
  return useQuery({
    queryKey: ["options", "iv-surface", symbol.toUpperCase()],
    queryFn: async (): Promise<{ data: IVSurface; missing_capabilities: string[] }> => {
      const { data, error } = await api.GET("/api/v1/options/{symbol}/iv-surface", {
        params: { path: { symbol: symbol.toUpperCase() } },
      });
      if (error || !data) throw new Error("IV surface request failed");
      return {
        data: data.data as IVSurface,
        missing_capabilities: data.meta?.missing_capabilities ?? [],
      };
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
}

export function useImpliedMove(symbol: string, enabled = true) {
  return useQuery({
    queryKey: ["options", "implied-move", symbol.toUpperCase()],
    enabled,
    queryFn: async (): Promise<ImpliedMove | null> => {
      const { data, error } = await api.GET("/api/v1/options/{symbol}/implied-move", {
        params: { path: { symbol: symbol.toUpperCase() } },
      });
      if (error || !data) throw new Error("implied move request failed");
      return (data.data as ImpliedMove | null) ?? null;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
}
