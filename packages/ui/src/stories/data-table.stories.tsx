// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Story } from "@ladle/react";
import { action } from "@ladle/react";

import { type ColumnDef, DataTable } from "../components/data-table";
import { DeltaBadge } from "../components/delta-badge";
import { Sparkline } from "../components/sparkline";
import { cn } from "../lib/cn";
import { formatCompact, formatNumber, heatClass } from "../lib/format";

interface Row {
  symbol: string;
  name: string;
  price: number;
  change: number;
  cap: number;
  trend: number[];
}

const NAMES = ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSM", "AVGO", "JPM", "XOM"];

const ROWS: Row[] = Array.from({ length: 500 }, (_, i) => {
  const s = Math.sin(i * 12.9898) * 43758.5453;
  const r = s - Math.floor(s);
  const base = NAMES[i % NAMES.length] ?? "X";
  return {
    symbol: i < NAMES.length ? base : `${base}${i}`,
    name: `${base} Inc.`,
    price: 20 + r * 900,
    change: (r - 0.5) * 7,
    cap: 1e9 * (1 + r * 3000),
    trend: Array.from(
      { length: 30 },
      (_, k) => 100 + Math.sin((k + i) / 4) * 3 + k * (r - 0.5) * 0.4,
    ),
  };
});

const COLUMNS: ColumnDef<Row, unknown>[] = [
  {
    accessorKey: "symbol",
    header: "Symbol",
    cell: (c) => <span className="font-mono font-medium">{c.getValue() as string}</span>,
  },
  {
    accessorKey: "name",
    header: "Name",
    cell: (c) => <span className="text-secondary">{c.getValue() as string}</span>,
  },
  {
    accessorKey: "price",
    header: "Price",
    meta: { numeric: true },
    cell: (c) => formatNumber(c.getValue() as number),
  },
  {
    accessorKey: "change",
    header: "1D",
    meta: { numeric: true, description: "Change since previous close" },
    cell: (c) => {
      const v = c.getValue() as number;
      return (
        <span className={cn("rounded-chip px-1.5 py-px", heatClass(v, 3))}>
          <DeltaBadge value={v} className="text-primary" />
        </span>
      );
    },
  },
  {
    accessorKey: "cap",
    header: "Mkt cap",
    meta: { numeric: true },
    cell: (c) => formatCompact(c.getValue() as number),
  },
  {
    id: "trend",
    header: "30D",
    enableSorting: false,
    cell: (c) => <Sparkline values={c.row.original.trend} />,
  },
];

export const Watchlist: Story = () => (
  <div className="flex flex-col gap-2">
    <p className="text-dense text-tertiary">
      500 rows, virtualized. Click a header to sort; focus the table and use ↑/↓, Home/End, Enter.
    </p>
    <DataTable
      label="Watchlist"
      columns={COLUMNS}
      data={ROWS}
      getRowId={(r) => r.symbol}
      onRowOpen={action("open")}
      className="h-[480px] max-w-4xl"
    />
  </div>
);
