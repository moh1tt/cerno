// SPDX-License-Identifier: AGPL-3.0-or-later
import {
  type ColumnDef,
  type Row,
  type RowData,
  type SortingState,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp } from "lucide-react";
import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";

import { cn } from "../lib/cn";

declare module "@tanstack/react-table" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- generics must match TanStack's
  interface ColumnMeta<TData extends RowData, TValue> {
    /** Right-aligned, tabular figures. */
    numeric?: boolean;
    /** Header tooltip / definition. */
    description?: string;
  }
}

export interface DataTableProps<T> {
  columns: ColumnDef<T, unknown>[];
  data: readonly T[];
  getRowId: (row: T) => string;
  /** Enter or double-click on a row. */
  onRowOpen?: (row: T) => void;
  /** Accessible name, e.g. "Watchlist". */
  label: string;
  initialSorting?: SortingState;
  /** Keep the first column visible while scrolling horizontally. */
  stickyFirstColumn?: boolean;
  /** Fallback row height in px before CSS `--row-height` is measured. */
  rowHeight?: number;
  className?: string;
}

function readRowHeight(el: HTMLElement | null, fallback: number): number {
  if (!el) return fallback;
  const value = parseFloat(getComputedStyle(el).getPropertyValue("--row-height"));
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

/**
 * Base data grid (§3): TanStack Table + Virtual, sticky header and first column, click-to-sort,
 * row height from the density token, keyboard navigation (↑/↓/Home/End, Enter opens).
 */
export function DataTable<T>({
  columns,
  data,
  getRowId,
  onRowOpen,
  label,
  initialSorting = [],
  stickyFirstColumn = true,
  rowHeight = 32,
  className,
}: DataTableProps<T>) {
  const [sorting, setSorting] = useState<SortingState>(initialSorting);
  const [active, setActive] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(rowHeight);

  // eslint-disable-next-line react-hooks/incompatible-library -- we don't run the React Compiler
  const table = useReactTable({
    data: data as T[],
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getRowId: (row) => getRowId(row),
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });
  const rows = table.getRowModel().rows;

  useEffect(() => setHeight(readRowHeight(scrollRef.current, rowHeight)), [rowHeight]);

  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => height,
    overscan: 12,
    initialRect: { width: 800, height: height * 20 },
  });
  useEffect(() => virtualizer.measure(), [height, virtualizer]);

  const focusRow = useCallback(
    (index: number) => {
      const next = Math.max(0, Math.min(rows.length - 1, index));
      setActive(next);
      virtualizer.scrollToIndex(next, { align: "auto" });
    },
    [rows.length, virtualizer],
  );

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const page = Math.max(
      1,
      Math.floor((scrollRef.current?.clientHeight ?? height * 10) / height) - 1,
    );
    const moves: Record<string, number> = {
      ArrowDown: active + 1,
      ArrowUp: active - 1,
      PageDown: active + page,
      PageUp: active - page,
      Home: 0,
      End: rows.length - 1,
    };
    const target = moves[e.key];
    if (target !== undefined) {
      e.preventDefault();
      focusRow(target);
    } else if (e.key === "Enter" && onRowOpen) {
      const row = rows[active];
      if (row) {
        e.preventDefault();
        onRowOpen(row.original);
      }
    }
  };

  const activeRow: Row<T> | undefined = rows[active];
  const items = virtualizer.getVirtualItems();
  const padTop = items[0]?.start ?? 0;
  const padBottom = virtualizer.getTotalSize() - (items[items.length - 1]?.end ?? 0);
  const colCount = table.getVisibleLeafColumns().length;
  const stickyCell = "sticky left-0 z-[1] bg-inherit";

  return (
    <div
      ref={scrollRef}
      role="grid"
      aria-label={label}
      aria-rowcount={rows.length + 1}
      aria-activedescendant={activeRow ? `row-${activeRow.id}` : undefined}
      tabIndex={0}
      onKeyDown={onKeyDown}
      className={cn(
        "relative overflow-auto rounded-card border border-subtle bg-surface",
        className,
      )}
    >
      <table className="w-full border-separate border-spacing-0 text-body" role="presentation">
        <thead className="sticky top-0 z-[2] bg-surface">
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id} role="row" aria-rowindex={1}>
              {group.headers.map((header, i) => {
                const sorted = header.column.getIsSorted();
                const numeric = header.column.columnDef.meta?.numeric;
                return (
                  <th
                    key={header.id}
                    role="columnheader"
                    aria-sort={
                      sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"
                    }
                    title={header.column.columnDef.meta?.description}
                    className={cn(
                      "h-row border-b border-subtle px-3 text-dense font-medium whitespace-nowrap text-secondary",
                      numeric ? "text-right" : "text-left",
                      i === 0 && stickyFirstColumn && stickyCell,
                    )}
                  >
                    {header.isPlaceholder ? null : header.column.getCanSort() ? (
                      <button
                        type="button"
                        tabIndex={-1}
                        onClick={header.column.getToggleSortingHandler()}
                        className={cn(
                          "inline-flex items-center gap-1 hover:text-primary",
                          numeric && "flex-row-reverse",
                        )}
                      >
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        {sorted === "asc" && <ArrowUp aria-hidden className="size-3" />}
                        {sorted === "desc" && <ArrowDown aria-hidden className="size-3" />}
                      </button>
                    ) : (
                      flexRender(header.column.columnDef.header, header.getContext())
                    )}
                  </th>
                );
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {padTop > 0 && (
            <tr aria-hidden>
              <td colSpan={colCount} style={{ height: padTop }} />
            </tr>
          )}
          {items.map((item) => {
            const row = rows[item.index];
            if (!row) return null;
            const isActive = item.index === active;
            return (
              <tr
                key={row.id}
                id={`row-${row.id}`}
                role="row"
                aria-rowindex={item.index + 2}
                aria-selected={isActive}
                data-active={isActive || undefined}
                onClick={() => setActive(item.index)}
                onDoubleClick={() => onRowOpen?.(row.original)}
                className={cn(
                  "bg-surface hover:bg-hover",
                  isActive && "bg-hover shadow-[inset_2px_0_0_var(--accent)]",
                  onRowOpen && "cursor-pointer",
                )}
              >
                {row.getVisibleCells().map((cell, i) => (
                  <td
                    key={cell.id}
                    role="gridcell"
                    className={cn(
                      "h-row border-b border-subtle px-3 whitespace-nowrap",
                      cell.column.columnDef.meta?.numeric && "tnum text-right",
                      i === 0 && stickyFirstColumn && stickyCell,
                    )}
                  >
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            );
          })}
          {padBottom > 0 && (
            <tr aria-hidden>
              <td colSpan={colCount} style={{ height: padBottom }} />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export type { ColumnDef, SortingState } from "@tanstack/react-table";
export { createColumnHelper } from "@tanstack/react-table";
