// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type Portfolio = Schemas["PortfolioOut"];
export type PortfolioIn = Schemas["PortfolioIn"];
export type Txn = Schemas["TxnOut"];
export type TxnIn = Schemas["TxnIn"];
export type PositionsData = Schemas["PositionsOut"];
export type PositionRow = Schemas["PositionOut"];

// ---------------------------------------------------------------------------
// Portfolio CRUD
// ---------------------------------------------------------------------------

export function usePortfolios() {
  return useQuery({
    queryKey: ["portfolios"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios");
      if (error || !data) throw new Error("portfolios request failed");
      return data;
    },
    staleTime: 60_000,
  });
}

export function usePortfolio(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("portfolio request failed");
      return data;
    },
    enabled: portfolioId > 0,
  });
}

export function useCreatePortfolio() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: PortfolioIn) => {
      const { data, error } = await api.POST("/api/v1/portfolios", { body });
      if (error || !data) throw new Error("create portfolio failed");
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolios"] }),
  });
}

export function useDeletePortfolio() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (portfolioId: number) => {
      const { error } = await api.DELETE("/api/v1/portfolios/{portfolio_id}", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error) throw new Error("delete portfolio failed");
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["portfolios"] }),
  });
}

// ---------------------------------------------------------------------------
// Transactions
// ---------------------------------------------------------------------------

export function useTransactions(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId, "transactions"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}/transactions", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("transactions request failed");
      return data;
    },
    enabled: portfolioId > 0,
    staleTime: 30_000,
  });
}

export function useAddTransaction(portfolioId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: TxnIn) => {
      const { data, error } = await api.POST("/api/v1/portfolios/{portfolio_id}/transactions", {
        params: { path: { portfolio_id: portfolioId } },
        body,
      });
      if (error || !data) throw new Error("add transaction failed");
      return data;
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["portfolios", portfolioId] });
    },
  });
}

export function useDeleteTransaction(portfolioId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (txnId: number) => {
      const { error } = await api.DELETE(
        "/api/v1/portfolios/{portfolio_id}/transactions/{txn_id}",
        { params: { path: { portfolio_id: portfolioId, txn_id: txnId } } },
      );
      if (error) throw new Error("delete transaction failed");
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["portfolios", portfolioId] });
    },
  });
}

// ---------------------------------------------------------------------------
// Analytics
// ---------------------------------------------------------------------------

export function usePositions(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId, "positions"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}/positions", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("positions request failed");
      return data;
    },
    enabled: portfolioId > 0,
    staleTime: 60_000,
  });
}

export function usePerformance(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId, "performance"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}/performance", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("performance request failed");
      return data;
    },
    enabled: portfolioId > 0,
    staleTime: 5 * 60_000,
  });
}

export function useAllocation(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId, "allocation"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}/allocation", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("allocation request failed");
      return data;
    },
    enabled: portfolioId > 0,
    staleTime: 5 * 60_000,
  });
}

export function useRisk(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId, "risk"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}/risk", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("risk request failed");
      return data;
    },
    enabled: portfolioId > 0,
    staleTime: 5 * 60_000,
  });
}

export function useExposure(portfolioId: number) {
  return useQuery({
    queryKey: ["portfolios", portfolioId, "exposure"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/portfolios/{portfolio_id}/exposure", {
        params: { path: { portfolio_id: portfolioId } },
      });
      if (error || !data) throw new Error("exposure request failed");
      return data;
    },
    enabled: portfolioId > 0,
    staleTime: 5 * 60_000,
  });
}
