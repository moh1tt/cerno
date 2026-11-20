// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";

import { ErrorState, Loading, ProviderBadge, Skeleton } from "@cerno/ui";

import { api } from "../lib/api/client";
import { PageHeader } from "../pages/placeholder";

export const Route = createFileRoute("/settings/providers")({
  component: ProvidersPage,
});

const NAMES: Record<string, string> = { demo: "Demo data", sec_edgar: "SEC EDGAR" };

/** Read-only view of the live capability routing; keys and the wizard arrive in P1-02. */
function ProvidersPage() {
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["capabilities"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/capabilities");
      if (error || !data) throw new Error("capabilities failed");
      return data;
    },
  });
  return (
    <div className="flex flex-col gap-5 p-4 md:p-6">
      <PageHeader
        title="Providers"
        description="Which provider answers each kind of data, in the order they're tried. Adding keys and the setup wizard arrive in Phase 1 (P1-02); for now set keys in .env."
      />
      {isPending && (
        <Loading label="Loading providers">
          <div className="flex flex-col gap-2">
            {Array.from({ length: 8 }, (_, i) => (
              <Skeleton key={i} className="h-8 w-full max-w-3xl" />
            ))}
          </div>
        </Loading>
      )}
      {isError && (
        <ErrorState detail="Couldn't reach the Cerno server." onRetry={() => void refetch()} />
      )}
      {data && (
        <table className="w-full max-w-3xl border-separate border-spacing-0 overflow-hidden rounded-card border border-subtle bg-surface text-body">
          <thead>
            <tr className="text-left text-dense text-secondary">
              <th className="h-row border-b border-subtle px-3 font-medium">Capability</th>
              <th className="h-row border-b border-subtle px-3 font-medium">Providers</th>
            </tr>
          </thead>
          <tbody>
            {data.data.map((route) => (
              <tr key={route.capability}>
                <td className="h-row border-b border-subtle px-3 font-mono text-dense">
                  {route.capability}
                </td>
                <td className="h-row border-b border-subtle px-3">
                  {route.providers.length ? (
                    <span className="flex flex-wrap gap-3">
                      {route.providers.map((p) => (
                        <ProviderBadge key={p} id={p} name={NAMES[p] ?? p} />
                      ))}
                    </span>
                  ) : (
                    <span className="text-dense text-tertiary">Not available yet</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
