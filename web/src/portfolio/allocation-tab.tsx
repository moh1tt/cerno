// SPDX-License-Identifier: AGPL-3.0-or-later
import { EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useAllocation } from "../lib/api/use-portfolio";

function fmt$(v: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(v);
}

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`;
}

function AllocationTable({
  title,
  rows,
  nameKey,
}: {
  title: string;
  rows: Record<string, unknown>[];
  nameKey: string;
}) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-medium text-primary">{title}</h3>
      <div className="overflow-x-auto rounded-md border border-subtle">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-subtle bg-surface-secondary">
              <th className="px-3 py-2 text-left text-xs font-medium text-secondary">{nameKey}</th>
              <th className="px-3 py-2 text-right text-xs font-medium text-secondary">Weight</th>
              <th className="px-3 py-2 text-right text-xs font-medium text-secondary">Value</th>
              <th className="px-3 py-2 text-xs font-medium text-secondary" aria-label="Bar" />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const name = String(row[nameKey] ?? "—");
              const weight = Number(row.weight ?? 0);
              const value = Number(row.value ?? 0);
              return (
                <tr key={name} className="border-b border-subtle hover:bg-hover">
                  <td className="px-3 py-2 text-primary">{name}</td>
                  <td className="tnum px-3 py-2 text-right text-secondary">{pct(weight)}</td>
                  <td className="tnum px-3 py-2 text-right text-secondary">{fmt$(value)}</td>
                  <td className="px-3 py-2">
                    <div className="h-2 overflow-hidden rounded-full bg-surface-secondary">
                      <div
                        className="h-full rounded-full bg-brand"
                        style={{ width: `${(weight * 100).toFixed(1)}%` }}
                      />
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function AllocationTab({ portfolioId }: { portfolioId: number }) {
  const { data, isLoading, error } = useAllocation(portfolioId);

  if (isLoading) return <Skeleton className="h-64 w-full rounded" />;
  if (error) return <ErrorState detail="Could not load allocation." />;

  const d = data?.data as
    | {
        total_market_value?: number;
        by_sector?: Record<string, unknown>[];
        by_cap?: Record<string, unknown>[];
      }
    | undefined;

  if (!d?.by_sector?.length && !d?.by_cap?.length) {
    return (
      <EmptyState
        title="No allocation data"
        description="Add buy transactions and market data to see sector and cap breakdown."
      />
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {d.total_market_value != null && (
        <p className="text-sm text-secondary">
          Total market value:{" "}
          <span className="tnum font-medium text-primary">{fmt$(d.total_market_value)}</span>
        </p>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        {d.by_sector && d.by_sector.length > 0 && (
          <AllocationTable title="By Sector" rows={d.by_sector} nameKey="sector" />
        )}
        {d.by_cap && d.by_cap.length > 0 && (
          <AllocationTable title="By Market Cap" rows={d.by_cap} nameKey="bucket" />
        )}
      </div>
    </div>
  );
}
