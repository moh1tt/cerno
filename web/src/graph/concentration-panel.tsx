// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Concentration risk flags panel (RG-8).
 */
import { EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useConcentrationFlags } from "../lib/api/use-graph";

const KIND_LABEL: Record<string, string> = {
  single_customer: "Single customer",
  single_supplier: "Single supplier",
  geo_concentration: "Geographic concentration",
};

const SEVERITY_STYLES: Record<string, string> = {
  high: "bg-down/15 text-down border-down/30",
  medium: "bg-warn/15 text-warn border-warn/30",
};

export function ConcentrationPanel({ ticker }: { ticker: string }) {
  const query = useConcentrationFlags(ticker);

  if (query.isPending) return <Skeleton className="h-32 w-full rounded-card" />;
  if (query.isError) return <ErrorState detail="Could not load concentration flags." />;

  const { flags } = query.data.data;

  if (!flags.length) {
    return (
      <EmptyState
        title="No concentration risks detected"
        description="No single-customer, single-supplier, or geographic concentration issues found."
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-secondary">
        {flags.length} concentration risk{flags.length !== 1 ? "s" : ""} detected
      </p>
      <div className="flex flex-col gap-2">
        {flags.map((f, i) => (
          <div
            key={i}
            className={`rounded-card border p-4 ${SEVERITY_STYLES[f.severity] ?? "bg-surface-2 text-primary"}`}
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-sm font-semibold">
                  {KIND_LABEL[f.kind] ?? f.kind}
                </p>
                {f.entity_name && (
                  <p className="mt-0.5 text-sm opacity-80">{f.entity_name}</p>
                )}
                <p className="mt-1 text-xs opacity-70">{f.metric}</p>
              </div>
              <span
                className={`shrink-0 rounded-full border px-2 py-0.5 text-xs font-semibold uppercase tracking-wide ${
                  SEVERITY_STYLES[f.severity] ?? ""
                }`}
              >
                {f.severity}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
