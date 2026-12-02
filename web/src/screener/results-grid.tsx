// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Screener results grid (SC-4): TanStack Table + Virtual, 10k rows smooth.
 * Sticky ticker column, column chooser, sort, inline sparklines, heat-coloring.
 */
import { useMemo, useRef, useState } from "react";
import {
  type ColumnDef,
  type SortingState,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Link } from "@tanstack/react-router";

import { DeltaBadge, EmptyState, Skeleton, cn } from "@cerno/ui";

import { type FieldMeta, type ScreenRow } from "../lib/api/use-screener";

const ROW_H = 36;

function fmt(v: number | null | undefined, decimals = 2): string {
  if (v == null) return "—";
  return v.toFixed(decimals);
}

function fmtCompact(v: number | null | undefined): string {
  if (v == null) return "—";
  if (Math.abs(v) >= 1e12) return `${(v / 1e12).toFixed(1)}T`;
  if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(1)}B`;
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (Math.abs(v) >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
  return v.toFixed(2);
}

/** Heat-colour a 0-100 score. */
function scoreBg(v: number | null | undefined): string {
  if (v == null) return "";
  if (v >= 80) return "text-up";
  if (v >= 60) return "text-up/70";
  if (v <= 20) return "text-down";
  if (v <= 40) return "text-down/70";
  return "text-secondary";
}

type RowKey = keyof ScreenRow;

/** Column definitions by field id. */
function buildColumns(visibleCols: string[], fields: FieldMeta[]): ColumnDef<ScreenRow>[] {
  const fieldMap = Object.fromEntries(fields.map((f) => [f.id, f]));

  const cols: ColumnDef<ScreenRow>[] = [
    // Sticky ticker
    {
      id: "ticker",
      accessorKey: "ticker",
      header: "Ticker",
      size: 90,
      enableSorting: true,
      cell: (info) => (
        <Link
          to="/t/$symbol"
          params={{ symbol: String(info.getValue()) }}
          className="font-semibold text-brand hover:underline"
        >
          {String(info.getValue())}
        </Link>
      ),
    },
    {
      id: "name",
      accessorKey: "name",
      header: "Name",
      size: 160,
      enableSorting: true,
      cell: (info) => (
        <span className="max-w-[160px] truncate text-primary">{String(info.getValue() ?? "")}</span>
      ),
    },
  ];

  for (const colId of visibleCols) {
    if (colId === "ticker" || colId === "name") continue;
    const meta = fieldMap[colId];
    if (!meta) continue;

    const isPercent = meta.unit === "%";
    const isScore = meta.unit === "score";
    const isUsd = meta.unit === "USD";

    cols.push({
      id: colId,
      accessorKey: colId as RowKey,
      header: meta.label,
      size: 90,
      enableSorting: true,
      cell: (info) => {
        const raw = info.getValue() as number | null | undefined;
        if (
          isPercent &&
          (colId.startsWith("pct_chg") ||
            colId.endsWith("_margin") ||
            colId === "roe" ||
            colId === "roa" ||
            colId === "fcf_yield" ||
            colId === "div_yield")
        ) {
          return <DeltaBadge value={raw != null ? raw * 100 : null} kind="absolute" digits={2} />;
        }
        if (isScore) {
          return <span className={cn("tnum font-semibold", scoreBg(raw))}>{fmt(raw, 1)}</span>;
        }
        if (isUsd) {
          return <span className="tnum text-primary">{fmtCompact(raw)}</span>;
        }
        return <span className="tnum text-primary">{fmt(raw, 2)}</span>;
      },
    });
  }

  return cols;
}

// --- Column chooser ---------------------------------------------------

const DEFAULT_COLS = [
  "ticker",
  "name",
  "sector",
  "price",
  "pct_chg_1d",
  "pct_chg_1w",
  "mkt_cap",
  "volume_ratio",
  "cerno_score",
  "quality_pct",
  "momentum_pct",
  "pe_ttm",
  "fcf_yield",
];

interface ColumnChooserProps {
  visible: string[];
  fields: FieldMeta[];
  onChange: (cols: string[]) => void;
  onClose: () => void;
}

function ColumnChooser({ visible, fields, onChange, onClose }: ColumnChooserProps) {
  const toggle = (id: string) => {
    if (id === "ticker") return; // always visible
    onChange(visible.includes(id) ? visible.filter((c) => c !== id) : [...visible, id]);
  };

  const categories = Array.from(new Set(fields.map((f) => f.category)));

  return (
    <div className="absolute right-0 top-full z-50 mt-1 max-h-96 w-72 overflow-y-auto rounded-card border border-subtle bg-surface-2 p-3 shadow-lg">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-dense font-semibold text-primary">Column chooser</span>
        <button onClick={onClose} className="text-tertiary hover:text-primary">
          ×
        </button>
      </div>
      {categories.map((cat) => (
        <div key={cat} className="mb-3">
          <p className="mb-1 text-micro font-semibold uppercase tracking-wide text-tertiary">
            {cat}
          </p>
          <div className="flex flex-col gap-0.5">
            {fields
              .filter((f) => f.category === cat)
              .map((f) => (
                <label key={f.id} className="flex items-center gap-2 text-dense text-primary">
                  <input
                    type="checkbox"
                    checked={visible.includes(f.id)}
                    disabled={f.id === "ticker"}
                    onChange={() => toggle(f.id)}
                    className="accent-brand"
                  />
                  {f.label}
                </label>
              ))}
          </div>
        </div>
      ))}
    </div>
  );
}

// --- Main grid --------------------------------------------------------

interface ResultsGridProps {
  rows: ScreenRow[];
  total: int;
  fields: FieldMeta[];
  isLoading?: boolean;
  sortBy: string;
  sortDesc: boolean;
  onSort: (col: string, desc: boolean) => void;
  onLoadMore?: () => void;
  hasMore?: boolean;
}

type int = number;

export function ResultsGrid({
  rows,
  total,
  fields,
  isLoading,
  sortBy,
  sortDesc,
  onSort,
  onLoadMore,
  hasMore,
}: ResultsGridProps) {
  const [visibleCols, setVisibleCols] = useState<string[]>(DEFAULT_COLS);
  const [showChooser, setShowChooser] = useState(false);

  const sorting: SortingState = [{ id: sortBy, desc: sortDesc }];

  const columns = useMemo(() => buildColumns(visibleCols, fields), [visibleCols, fields]);

  const table = useReactTable({
    data: rows,
    columns,
    state: { sorting },
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    manualSorting: true,
    onSortingChange: (updater) => {
      const next = typeof updater === "function" ? updater(sorting) : updater;
      const first = next[0];
      if (first) {
        onSort(first.id, first.desc);
      }
    },
  });

  const parentRef = useRef<HTMLDivElement>(null);
  const { rows: tableRows } = table.getRowModel();

  const rowVirtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ROW_H,
    overscan: 15,
  });

  const virtualItems = rowVirtualizer.getVirtualItems();
  const totalSize = rowVirtualizer.getTotalSize();

  if (isLoading) {
    return (
      <div className="flex flex-col gap-1">
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-9 w-full rounded" />
        ))}
      </div>
    );
  }

  if (rows.length === 0 && !isLoading) {
    return (
      <EmptyState
        title="No results"
        description="Adjust your filters or choose a broader universe."
      />
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {/* Toolbar: count + column chooser */}
      <div className="relative flex items-center justify-between">
        <span className="text-dense text-secondary">
          {total.toLocaleString()} result{total !== 1 ? "s" : ""}
          {rows.length < total && ` (showing ${rows.length.toLocaleString()})`}
        </span>
        <button
          onClick={() => setShowChooser((v) => !v)}
          className="rounded border border-subtle px-2 py-1 text-dense text-secondary hover:text-primary"
        >
          Columns ↕
        </button>
        {showChooser && (
          <ColumnChooser
            visible={visibleCols}
            fields={fields}
            onChange={setVisibleCols}
            onClose={() => setShowChooser(false)}
          />
        )}
      </div>

      {/* Virtual table */}
      <div
        ref={parentRef}
        className="max-h-[600px] overflow-auto rounded-card border border-subtle"
        style={{ scrollbarGutter: "stable" }}
      >
        <table className="w-full table-fixed border-collapse text-dense">
          <thead className="sticky top-0 z-10 bg-surface-2">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="border-b border-subtle">
                {hg.headers.map((header) => {
                  const sorted = sorting.find((s) => s.id === header.id);
                  return (
                    <th
                      key={header.id}
                      style={{ width: header.getSize() }}
                      className={cn(
                        "px-3 py-2 text-left font-medium text-secondary",
                        header.column.getCanSort() &&
                          "cursor-pointer select-none hover:text-primary",
                        header.id === "ticker" && "sticky left-0 z-20 bg-surface-2",
                      )}
                      onClick={header.column.getToggleSortingHandler()}
                    >
                      <span className="flex items-center gap-1">
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        {sorted ? (sorted.desc ? " ↓" : " ↑") : ""}
                      </span>
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody style={{ height: `${totalSize}px`, display: "block", position: "relative" }}>
            {virtualItems.map((vi) => {
              const row = tableRows[vi.index];
              if (!row) return null;
              return (
                <tr
                  key={row.id}
                  data-index={vi.index}
                  style={{
                    height: `${vi.size}px`,
                    transform: `translateY(${vi.start}px)`,
                    position: "absolute",
                    width: "100%",
                    display: "table",
                    tableLayout: "fixed",
                  }}
                  className="border-b border-subtle hover:bg-surface-2"
                >
                  {row.getVisibleCells().map((cell) => (
                    <td
                      key={cell.id}
                      style={{ width: cell.column.getSize() }}
                      className={cn(
                        "overflow-hidden px-3 py-1.5 text-right",
                        cell.column.id === "ticker" && "sticky left-0 z-10 bg-surface text-left",
                        cell.column.id === "name" && "text-left",
                      )}
                    >
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Load more */}
      {hasMore && onLoadMore && (
        <button
          onClick={onLoadMore}
          className="mt-1 w-full rounded border border-subtle py-2 text-dense text-secondary hover:bg-surface-2 hover:text-primary"
        >
          Load more
        </button>
      )}
    </div>
  );
}
