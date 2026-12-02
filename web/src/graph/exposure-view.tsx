// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Tier-2/3 exposure table (RG-5 prerequisite).
 * Shows all indirect counterparties with computed path exposure.
 */
import { EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useGraphExposure } from "../lib/api/use-graph";

export function ExposureView({ ticker }: { ticker: string }) {
  const query = useGraphExposure(ticker);

  if (query.isPending) return <Skeleton className="h-48 w-full rounded-card" />;
  if (query.isError) return <ErrorState detail="Could not load exposure data." />;

  const { rows } = query.data.data;

  if (!rows.length) {
    return (
      <EmptyState
        title="No exposure data"
        description="Run 'Graph exposure precompute' in the Jobs page to compute tier-2/3 connections."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-card border border-subtle">
      <table className="w-full text-left text-dense">
        <thead className="border-b border-subtle bg-surface-2">
          <tr>
            <th className="px-3 py-2 font-medium text-secondary">Company</th>
            <th className="px-3 py-2 font-medium text-secondary">Tier</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Exposure</th>
            <th className="px-3 py-2 font-medium text-secondary">Path (edges)</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.node_id} className="border-t border-subtle hover:bg-surface-2">
              <td className="px-3 py-2">
                {r.ticker && (
                  <span className="mr-1.5 font-mono text-xs font-semibold text-brand">
                    {r.ticker}
                  </span>
                )}
                <span className="text-secondary">{r.name ?? r.node_id}</span>
              </td>
              <td className="px-3 py-2 text-tertiary">T{r.tier}</td>
              <td className="tnum px-3 py-2 text-right">
                <span
                  className={
                    r.exposure >= 0.5
                      ? "text-down"
                      : r.exposure >= 0.2
                        ? "text-warn"
                        : "text-secondary"
                  }
                >
                  {(r.exposure * 100).toFixed(1)}%
                </span>
              </td>
              <td className="px-3 py-2 text-xs text-tertiary">
                {r.best_path.length} edge{r.best_path.length !== 1 ? "s" : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="p-2 text-xs text-tertiary">
        Exposure = product of edge weights × confidences along best path. Colors: red ≥50%, orange
        ≥20%.
      </p>
    </div>
  );
}
