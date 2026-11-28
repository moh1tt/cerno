// SPDX-License-Identifier: AGPL-3.0-or-later
import { DeltaBadge, EmptyState, ErrorState, Skeleton, cn } from "@cerno/ui";

import { type PositionRow, usePositions } from "../lib/api/use-portfolio";

function fmt$(v: number | null | undefined, digits = 2): string {
  if (v == null) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v);
}

function fmtQty(v: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 }).format(v);
}

function PositionRow({ pos }: { pos: PositionRow }) {
  const hasMv = pos.market_value != null;
  return (
    <tr className="border-b border-subtle hover:bg-hover">
      <td className="px-3 py-2 font-medium text-primary">{pos.symbol}</td>
      <td className="px-3 py-2 tnum text-right">{fmtQty(pos.quantity)}</td>
      <td className="px-3 py-2 tnum text-right">{fmt$(pos.last_price)}</td>
      <td className="px-3 py-2 tnum text-right">{fmt$(pos.market_value)}</td>
      <td className="px-3 py-2 tnum text-right">{fmt$(pos.avg_cost)}</td>
      <td className="px-3 py-2 tnum text-right">{fmt$(pos.cost_basis)}</td>
      <td className="px-3 py-2 tnum text-right">
        {hasMv && pos.unrealized_pnl != null ? (
          <DeltaBadge value={pos.unrealized_pnl} kind="absolute" glyph />
        ) : (
          <span className="text-secondary">—</span>
        )}
      </td>
      <td className="px-3 py-2 tnum text-right">
        {hasMv && pos.unrealized_pnl_pct != null ? (
          <DeltaBadge value={pos.unrealized_pnl_pct * 100} kind="percent" glyph />
        ) : (
          <span className="text-secondary">—</span>
        )}
      </td>
      <td className="px-3 py-2 tnum text-right">
        <DeltaBadge value={pos.realized_pnl} kind="absolute" glyph />
      </td>
    </tr>
  );
}

function SummaryRow({
  label,
  value,
  highlight,
}: {
  label: string;
  value: string;
  highlight?: boolean;
}) {
  return (
    <div className={cn("flex items-center justify-between gap-4 py-1", highlight && "font-medium")}>
      <span className="text-secondary">{label}</span>
      <span className="tnum text-primary">{value}</span>
    </div>
  );
}

export function HoldingsTab({ portfolioId }: { portfolioId: number }) {
  const { data, isLoading, error } = usePositions(portfolioId);

  if (isLoading) return <Skeleton className="h-64 w-full rounded" />;
  if (error) return <ErrorState detail="Could not load positions." />;

  const d = data?.data;
  if (!d) return <EmptyState title="No data" />;

  const positions = d.positions ?? [];

  return (
    <div className="flex flex-col gap-6">
      {/* Summary strip */}
      <div className="grid grid-cols-2 gap-x-6 gap-y-0 rounded-md border border-subtle p-4 sm:grid-cols-3 lg:grid-cols-6">
        <SummaryRow label="Cost basis" value={fmt$(d.total_cost_basis)} />
        <SummaryRow label="Market value" value={fmt$(d.total_market_value)} />
        <SummaryRow label="Unrealized P&L" value={fmt$(d.total_unrealized_pnl)} />
        <SummaryRow label="Realized P&L" value={fmt$(d.total_realized_pnl)} />
        <SummaryRow label="Dividends" value={fmt$(d.total_dividends)} />
        <SummaryRow label="Cash balance" value={fmt$(d.cash_balance)} />
      </div>

      {positions.length === 0 ? (
        <EmptyState
          title="No open positions"
          description="Add transactions to see holdings here."
        />
      ) : (
        <div className="overflow-x-auto rounded-md border border-subtle">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-subtle bg-surface-secondary">
                {[
                  "Symbol", "Qty", "Price", "Mkt Value", "Avg Cost",
                  "Cost Basis", "Unrealized", "Unreal %", "Realized",
                ].map((h) => (
                  <th
                    key={h}
                    className={cn(
                      "px-3 py-2 text-xs font-medium text-secondary",
                      h === "Symbol" ? "text-left" : "text-right",
                    )}
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {positions.map((pos) => (
                <PositionRow key={pos.symbol} pos={pos} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
