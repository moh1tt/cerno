// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link, createFileRoute } from "@tanstack/react-router";

import { ErrorState, Loading, Skeleton } from "@cerno/ui";

import { useProviders } from "../lib/api/use-providers";
import { PageHeader } from "../pages/placeholder";
import { ProviderTable } from "../settings/provider-table";
import { CapabilityRouting } from "../settings/routing";

export const Route = createFileRoute("/settings/providers")({
  component: ProvidersPage,
});

/** Settings › Providers (§5.10; MD-3, MD-5, MD-6, MD-7). */
function ProvidersPage() {
  const { data, isPending, isError, refetch } = useProviders();
  return (
    <div className="flex min-w-0 flex-col gap-8 p-4 md:p-6">
      <PageHeader
        title="Providers"
        description="Where your data comes from, how each source is doing, and how many free calls are left. Keys stay on this computer."
        actions={
          <Link
            to="/setup"
            search={{ step: "keys" }}
            className="inline-flex h-8 items-center rounded-button bg-accent px-3 text-body font-medium text-accent-contrast hover:opacity-90"
          >
            Add keys
          </Link>
        }
      />
      {isPending && (
        <Loading label="Loading providers">
          <div className="flex flex-col gap-2">
            {Array.from({ length: 8 }, (_, i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        </Loading>
      )}
      {isError && (
        <ErrorState detail="Couldn't reach the Cerno server." onRetry={() => void refetch()} />
      )}
      {data && (
        <>
          <section aria-label="Installed providers" className="flex min-w-0 flex-col gap-2">
            <ProviderTable providers={data} />
            <p className="text-dense text-tertiary">
              Keys in <code className="font-mono">.env</code> always win and can only be changed
              there. Call budgets reset on each provider's schedule; Cerno never goes past them.
            </p>
          </section>
          <CapabilityRouting providers={data} />
        </>
      )}
    </div>
  );
}
