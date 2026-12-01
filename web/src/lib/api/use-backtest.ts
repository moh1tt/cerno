// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

// Inline types — regenerate with `pnpm gen:api` once the server is updated.
export interface FactorInfo {
  id: string;
  label: string;
  group: string;
}

export interface ICPoint {
  date: string;
  ic: number;
}

export interface ICHorizon {
  horizon: number;
  series: ICPoint[];
  mean_ic: number;
  std_ic: number;
  ic_ir: number;
  t_stat: number;
  n_obs: number;
}

export interface ICOut {
  factor: string;
  horizons: ICHorizon[];
}

export interface QuantilePoint {
  date: string;
  returns: Record<string, number>;
  spread: number;
  cumulative: Record<string, number>;
}

export interface QuantileStats {
  quantile: number;
  cagr: number;
  sharpe: number;
  max_drawdown: number;
  annualised_vol: number;
  n_obs: number;
}

export interface TurnoverPoint {
  rebalance_date: string;
  turnover: number;
  cost_bps: number;
}

export interface QuantileOut {
  factor: string;
  series: QuantilePoint[];
  stats: QuantileStats[];
  turnover: TurnoverPoint[];
  spread_sharpe: number;
  n_securities: number;
}

export interface BacktestOut {
  ic: ICOut;
  quantiles: QuantileOut;
  missing_capabilities: string[];
}

interface BacktestEnvelope {
  data: BacktestOut;
  meta: { missing_capabilities: string[] };
}

interface FactorListEnvelope {
  data: FactorInfo[];
  meta: { missing_capabilities: string[] };
}

export function useBacktestFactors() {
  return useQuery({
    queryKey: ["backtest", "factors"],
    queryFn: async (): Promise<FactorInfo[]> => {
      const res = await fetch("/api/v1/backtest/factors");
      if (!res.ok) throw new Error("backtest/factors failed");
      const json: FactorListEnvelope = await res.json();
      return json.data;
    },
    staleTime: Infinity,
  });
}

export interface BacktestParams {
  factor: string;
  startDate?: string;
  endDate?: string;
  horizons?: string;
  costBps?: number;
}

export function useBacktest(params: BacktestParams, enabled = true, runId = 0) {
  return useQuery({
    queryKey: ["backtest", "run", params, runId],
    queryFn: async (): Promise<BacktestOut> => {
      const qs = new URLSearchParams({ factor: params.factor });
      if (params.startDate) qs.set("start_date", params.startDate);
      if (params.endDate) qs.set("end_date", params.endDate);
      if (params.horizons) qs.set("horizons", params.horizons);
      if (params.costBps != null) qs.set("cost_bps", String(params.costBps));
      const res = await fetch(`/api/v1/backtest/run?${qs.toString()}`);
      if (!res.ok) throw new Error("backtest/run failed");
      const json: BacktestEnvelope = await res.json();
      return json.data;
    },
    enabled: enabled && params.factor.length > 0,
    staleTime: 10 * 60_000,
  });
}
