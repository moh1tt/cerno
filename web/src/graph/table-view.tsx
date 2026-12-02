// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Flat table of tier-1 counterparties for the selected entity (RG-4).
 */
import { useState } from "react";

import { EmptyState, Skeleton } from "@cerno/ui";

import type { TableRow } from "../lib/api/use-graph";

type SortKey = "confidence" | "weight" | "type";

type Props = {
  rows: TableRow[];
  loading: boolean;
  ticker: string;
};

const DIR_LABEL: Record<string, string> = {
  upstream: "Supplier",
  downstream: "Customer",
  peer: "Peer",
};

function sortRows(rows: TableRow[], key: SortKey, desc: boolean): TableRow[] {
  return [...rows].sort((a, b) => {
    const av = key === "type" ? a.type : key === "weight" ? (a.weight ?? -1) : a.confidence;
    const bv = key === "type" ? b.type : key === "weight" ? (b.weight ?? -1) : b.confidence;
    if (av < bv) return desc ? 1 : -1;
    if (av > bv) return desc ? -1 : 1;
    return 0;
  });
}

function ColHead({
  label,
  col,
  sortKey,
  sortDesc,
  onSort,
}: {
  label: string;
  col: SortKey;
  sortKey: SortKey;
  sortDesc: boolean;
  onSort: (k: SortKey) => void;
}) {
  const active = sortKey === col;
  return (
    <th
      scope="col"
      className="cursor-pointer select-none whitespace-nowrap px-3 py-2 text-left text-xs font-medium text-secondary"
      onClick={() => onSort(col)}
    >
      {label}
      {active && <span className="ml-1 text-primary">{sortDesc ? "↓" : "↑"}</span>}
    </th>
  );
}

export function GraphTableView({ rows, loading, ticker }: Props) {
  const [sortKey, setSortKey] = useState<SortKey>("confidence");
  const [sortDesc, setSortDesc] = useState(true);

  function handleSort(k: SortKey) {
    if (k === sortKey) setSortDesc((d) => !d);
    else {
      setSortKey(k);
      setSortDesc(true);
    }
  }

  if (loading) return <Skeleton className="h-48 w-full rounded" />;
  if (!rows.length)
    return (
      <EmptyState
        title="No relationships"
        description={`No tier-1 counterparties found for ${ticker}.`}
      />
    );

  const sorted = sortRows(rows, sortKey, sortDesc);

  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full text-sm">
        <thead className="border-b border-border bg-surface-raised">
          <tr>
            <th scope="col" className="px-3 py-2 text-left text-xs font-medium text-secondary">
              Entity
            </th>
            <ColHead
              label="Relationship"
              col="type"
              sortKey={sortKey}
              sortDesc={sortDesc}
              onSort={handleSort}
            />
            <th scope="col" className="px-3 py-2 text-left text-xs font-medium text-secondary">
              Direction
            </th>
            <ColHead
              label="Confidence"
              col="confidence"
              sortKey={sortKey}
              sortDesc={sortDesc}
              onSort={handleSort}
            />
            <ColHead
              label="Weight"
              col="weight"
              sortKey={sortKey}
              sortDesc={sortDesc}
              onSort={handleSort}
            />
            <th scope="col" className="px-3 py-2 text-left text-xs font-medium text-secondary">
              Method
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {sorted.map((row, i) => (
            <tr key={i} className="hover:bg-surface-raised">
              <td className="px-3 py-2">
                <span className="font-medium text-primary">
                  {row.entity.ticker ?? row.entity.name}
                </span>
                {row.entity.ticker && (
                  <span className="ml-2 text-xs text-secondary">{row.entity.name}</span>
                )}
              </td>
              <td className="px-3 py-2 text-xs">{row.type.replace(/_/g, " ")}</td>
              <td className="px-3 py-2 text-xs text-secondary">
                {DIR_LABEL[row.direction] ?? row.direction}
              </td>
              <td className="px-3 py-2 tabular-nums">{(row.confidence * 100).toFixed(0)} %</td>
              <td className="px-3 py-2 tabular-nums text-secondary">
                {row.weight != null ? `${(row.weight * 100).toFixed(1)} %` : "—"}
              </td>
              <td className="px-3 py-2 text-xs text-secondary">{row.method.replace(/_/g, " ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
