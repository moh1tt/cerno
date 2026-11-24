// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type FilingItem = Schemas["FilingOut"];
export type FormGroup = Schemas["FormGroup"];
export type FilingDocument = Schemas["DocumentOut"];
export type FilingSection = Schemas["SectionOut"];
export type RiskDiff = Schemas["RiskDiffOut"];
export type DiffSentence = Schemas["DiffSentenceOut"];

/** SEC filings, newest first (EQ-80). */
export function useFilings(symbol: string) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["filings", sym],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/filings/{symbol}", {
        params: { path: { symbol: sym } },
      });
      if (error || !data) throw new Error("filings request failed");
      return data;
    },
    staleTime: 10 * 60_000,
    retry: 1,
  });
}

/** One filing split into its Items (EQ-81); `data` is null without a document provider. */
export function useFilingDocument(symbol: string, accession: string | undefined) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["filing-document", sym, accession],
    enabled: !!accession,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/filings/{symbol}/{accession}", {
        params: { path: { symbol: sym, accession: accession ?? "" } },
      });
      if (error || !data) throw new Error("filing request failed");
      return data;
    },
    staleTime: Infinity,
    retry: 1,
  });
}

/** Risk-factor changes against the prior 10-K (EQ-82). */
export function useRiskDiff(symbol: string, accession: string | undefined, enabled: boolean) {
  const sym = symbol.trim().toUpperCase();
  return useQuery({
    queryKey: ["risk-diff", sym, accession],
    enabled: enabled && !!accession,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/filings/{symbol}/{accession}/risk-diff", {
        params: { path: { symbol: sym, accession: accession ?? "" } },
      });
      if (error || !data) throw new Error("risk-factor diff request failed");
      return data.data;
    },
    staleTime: Infinity,
    retry: 1,
  });
}
