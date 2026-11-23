// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { type Schemas, api } from "./client";

export type ProviderInfo = Schemas["ProviderInfo"];
export type TestResult = Schemas["TestResult"];
export type Onboarding = Schemas["Onboarding"];
export type OnboardingUpdate = Schemas["OnboardingUpdate"];

/** FastAPI error bodies carry a plain-language `detail` string. */
function detail(error: unknown, fallback: string): string {
  if (error && typeof error === "object" && "detail" in error) {
    const d = (error as { detail: unknown }).detail;
    if (typeof d === "string") return d;
  }
  return fallback;
}

/** Installed providers with config state, declared limits and the last Test result. */
export function useProviders() {
  return useQuery({
    queryKey: ["providers"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/providers");
      if (error || !data) throw new Error("Couldn't load providers");
      return data.data;
    },
  });
}

/** Run a provider's healthcheck with typed-in values (nothing is saved). */
export function useTestProvider(providerId: string) {
  return useMutation({
    mutationFn: async (values: Record<string, string>): Promise<TestResult> => {
      const { data, error } = await api.POST("/api/v1/providers/{provider_id}/test", {
        params: { path: { provider_id: providerId } },
        body: { values },
      });
      if (error || !data) throw new Error(detail(error, "The test didn't run — is Cerno running?"));
      return data;
    },
  });
}

/** Save keys (encrypted on the server); refreshes providers, health and capabilities. */
export function useSaveProvider(providerId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (values: Record<string, string>): Promise<ProviderInfo> => {
      const { data, error } = await api.PUT("/api/v1/providers/{provider_id}/config", {
        params: { path: { provider_id: providerId } },
        body: { values },
      });
      if (error || !data) throw new Error(detail(error, "Couldn't save the key"));
      return data;
    },
    onSuccess: (info) => {
      qc.setQueryData<ProviderInfo[]>(["providers"], (old) =>
        old?.map((p) => (p.id === info.id ? info : p)),
      );
      void qc.invalidateQueries({ queryKey: ["health"] });
      void qc.invalidateQueries({ queryKey: ["capabilities"] });
    },
  });
}

/** First-run state; `undefined` while loading or when the server is unreachable. */
export function useOnboarding() {
  return useQuery({
    queryKey: ["onboarding"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/onboarding");
      if (error || !data) throw new Error("Couldn't load setup state");
      return data.data;
    },
    staleTime: Infinity,
    retry: false,
  });
}

export function useUpdateOnboarding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: OnboardingUpdate): Promise<Onboarding> => {
      const { data, error } = await api.PUT("/api/v1/onboarding", { body });
      if (error || !data) throw new Error(detail(error, "Couldn't save your choices"));
      return data.data;
    },
    onSuccess: (state) => qc.setQueryData(["onboarding"], state),
  });
}
