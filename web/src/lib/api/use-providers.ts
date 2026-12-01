// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { type Schemas, api } from "./client";

export type ProviderInfo = Schemas["ProviderInfo"];
export type CapabilityRoute = Schemas["CapabilityRoute"];
export type TestResult = Schemas["cerno__app__routes_providers__TestResult"];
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

function useProviderUpdated() {
  const qc = useQueryClient();
  return (info: ProviderInfo) => {
    qc.setQueryData<ProviderInfo[]>(["providers"], (old) =>
      old?.map((p) => (p.id === info.id ? info : p)),
    );
    void qc.invalidateQueries({ queryKey: ["health"] });
    void qc.invalidateQueries({ queryKey: ["capabilities"] });
  };
}

/** Turn a provider on or off without touching its keys. */
export function useSetProviderEnabled(providerId: string) {
  const updated = useProviderUpdated();
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<ProviderInfo> => {
      const { data, error } = await api.PUT("/api/v1/providers/{provider_id}/config", {
        params: { path: { provider_id: providerId } },
        body: { enabled },
      });
      if (error || !data) throw new Error(detail(error, "Couldn't change the provider"));
      return data;
    },
    onSuccess: updated,
  });
}

/** Forget keys saved in the app (keys in .env are untouched). */
export function useClearProvider(providerId: string) {
  const updated = useProviderUpdated();
  return useMutation({
    mutationFn: async (): Promise<ProviderInfo> => {
      const { data, error } = await api.DELETE("/api/v1/providers/{provider_id}/config", {
        params: { path: { provider_id: providerId } },
        // Mutating endpoints only accept JSON requests (cross-site protection).
        headers: { "Content-Type": "application/json" },
      });
      if (error || !data) throw new Error(detail(error, "Couldn't forget the key"));
      return data;
    },
    onSuccess: updated,
  });
}

/** Provider order per capability (every installed candidate, configured or not). */
export function useCapabilities() {
  return useQuery({
    queryKey: ["capabilities"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/capabilities");
      if (error || !data) throw new Error("Couldn't load routing");
      return data.data;
    },
  });
}

/** Save a capability's provider order (empty = back to the default); optimistic. */
export function useSetPriority() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ capability, providers }: { capability: string; providers: string[] }) => {
      const { data, error } = await api.PUT("/api/v1/capabilities/{capability}/priority", {
        params: { path: { capability } },
        body: { providers },
      });
      if (error || !data) throw new Error(detail(error, "Couldn't save the order"));
      return data;
    },
    onMutate: ({ capability, providers }) => {
      const previous = qc.getQueryData<CapabilityRoute[]>(["capabilities"]);
      if (providers.length)
        qc.setQueryData<CapabilityRoute[]>(["capabilities"], (old) =>
          old?.map((r) =>
            r.capability === capability
              ? {
                  ...r,
                  custom: true,
                  candidates: providers.flatMap((id) => r.candidates.filter((c) => c.id === id)),
                }
              : r,
          ),
        );
      return { previous };
    },
    onError: (_e, _v, context) => qc.setQueryData(["capabilities"], context?.previous),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["capabilities"] }),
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
