// SPDX-License-Identifier: AGPL-3.0-or-later
/** Sector × periods performance matrix (SM-10). */
import { DeltaBadge, EmptyState, Skeleton, cn } from "@cerno/ui";

import { type SectorPerfRow } from "../lib/api/use-markets";

const PERIODS = [
  { key: "ret_1d" as const, label: "1D" },
  { key: "ret_1w" as const, label: "1W" },
  { key: "ret_1m" as const, label: "1M" },
  { key: "ret_3m" as const, label: "3M" },
  { key: "ret_ytd" as const, label: "YTD" },
  { key: "ret_1y" as const, label: "1Y" },
];

function cellBg(v: number | null | undefined): string {
  if (v == null) return "";
  if (v > 0.03) return "bg-up/20";
  if (v > 0.01) return "bg-up/10";
  if (v < -0.03) return "bg-down/20";
  if (v < -0.01) return "bg-down/10";
  return "";
}

interface SectorMatrixProps {
  rows: SectorPerfRow[];
}

export function SectorMatrix({ rows }: SectorMatrixProps) {
  if (rows.length === 0) {
    return <EmptyState title="No sector data" description="Runs after daily prices are synced." />;
  }

  return (
    <div className="overflow-x-auto rounded-card border border-subtle">
      <table className="w-full text-left text-dense">
        <thead className="border-b border-subtle bg-surface-2">
          <tr>
            <th className="px-3 py-2 font-medium text-secondary">Sector</th>
            {PERIODS.map((p) => (
              <th key={p.key} className="px-3 py-2 text-right font-medium text-secondary">
                {p.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.sector_id} className="border-t border-subtle hover:bg-surface-2">
              <td className="px-3 py-2 font-medium text-primary">{row.sector_name}</td>
              {PERIODS.map((p) => {
                const v = row[p.key];
                return (
                  <td key={p.key} className={cn("px-3 py-2 text-right tnum", cellBg(v))}>
                    <DeltaBadge value={v != null ? v * 100 : null} kind="absolute" digits={2} />
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SectorMatrixSkeleton() {
  return (
    <div className="rounded-card border border-subtle">
      <div className="flex gap-2 border-b border-subtle bg-surface-2 px-3 py-2">
        {["Sector", ...PERIODS.map((p) => p.label)].map((l) => (
          <Skeleton key={l} className="h-4 w-10 rounded" />
        ))}
      </div>
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="flex gap-2 border-t border-subtle px-3 py-2">
          <Skeleton className="h-4 w-28 rounded" />
          {PERIODS.map((p) => (
            <Skeleton key={p.key} className="h-4 w-12 rounded" />
          ))}
        </div>
      ))}
    </div>
  );
}
