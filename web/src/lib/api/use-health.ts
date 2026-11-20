// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";

import { api, type Health } from "./client";

/** `/api/v1/health`, refreshed every minute. `undefined` while loading or unreachable. */
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: async (): Promise<Health> => {
      const { data, error } = await api.GET("/api/v1/health");
      if (error || !data) throw new Error("health check failed");
      return data.data;
    },
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: 1,
  });
}
