// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";
import { useMemo } from "react";

import { EmptyState, ErrorState, Loading, Skeleton } from "@cerno/ui";

import { useDatasets } from "../lib/api/use-datasets";
import { useProviders } from "../lib/api/use-providers";
import { PageHeader } from "../pages/placeholder";
import { DATASET_STATUS, DatasetCard } from "../settings/dataset-card";

export const Route = createFileRoute("/settings/data-health")({
  component: DataHealthPage,
});

/** Settings › Data health (§5.10): freshness, rows, providers and failed checks per dataset. */
function DataHealthPage() {
  const { data, isPending, isError, refetch } = useDatasets();
  const providers = useProviders();
  const names = useMemo(
    () => Object.fromEntries((providers.data ?? []).map((p) => [p.id, p.display_name])),
    [providers.data],
  );
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const d of data ?? []) c[d.status] = (c[d.status] ?? 0) + 1;
    return c;
  }, [data]);
  return (
    <div className="flex min-w-0 flex-col gap-6 p-4 md:p-6">
      <PageHeader
        title="Data health"
        description="Every dataset Cerno keeps: how fresh it is, how many rows, which provider filled it, and whether its sanity checks pass."
      />
      {isPending && (
        <Loading label="Loading datasets">
          <div className="grid gap-3 lg:grid-cols-2">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-44 w-full" />
            ))}
          </div>
        </Loading>
      )}
      {isError && (
        <ErrorState detail="Couldn't reach the Cerno server." onRetry={() => void refetch()} />
      )}
      {data && data.length === 0 && (
        <EmptyState title="No datasets" description="This version of Cerno doesn't register any." />
      )}
      {data && data.length > 0 && (
        <>
          <p
            aria-label="Summary"
            className="flex flex-wrap gap-x-4 gap-y-1 text-dense text-secondary"
          >
            {Object.entries(DATASET_STATUS)
              .filter(([k]) => counts[k])
              .map(([k, s]) => (
                <span key={k} className="tabular-nums">
                  {counts[k]} {s.text.toLowerCase()}
                </span>
              ))}
          </p>
          {data.every((d) => d.status === "demo") && (
            <p className="rounded-card border border-subtle bg-surface p-3 text-dense text-secondary">
              You're on demo data, so nothing is stored yet. Add a provider key and these fill up as
              syncs run.
            </p>
          )}
          {data.some((d) => !d.sync_available) && (
            <p className="text-dense text-tertiary">
              Datasets without a <span className="font-medium">Sync now</span> button get their sync
              jobs in upcoming updates.
            </p>
          )}
          <ul className="grid gap-3 lg:grid-cols-2">
            {data.map((d) => (
              <DatasetCard key={d.id} dataset={d} providerNames={names} />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
