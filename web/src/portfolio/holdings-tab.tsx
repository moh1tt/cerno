// SPDX-License-Identifier: AGPL-3.0-or-later
import { Plus, X } from "lucide-react";
import { useState } from "react";

import { DeltaBadge, EmptyState, ErrorState, Skeleton, cn } from "@cerno/ui";

import {
  type PositionRow,
  type TxnIn,
  useAddTransaction,
  usePositions,
} from "../lib/api/use-portfolio";

// ── Add trade modal ───────────────────────────────────────────────────────────

function AddTradeModal({ portfolioId, onClose }: { portfolioId: number; onClose: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const [form, setForm] = useState<TxnIn>({
    trade_date: today,
    symbol: "",
    kind: "buy",
    quantity: 0,
    price: 0,
    fees: 0,
  });
  const mutation = useAddTransaction(portfolioId);

  const set = (k: keyof TxnIn, v: string | number) => setForm((f) => ({ ...f, [k]: v }));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    mutation.mutate({ ...form, symbol: form.symbol.toUpperCase() }, { onSuccess: onClose });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="w-full max-w-sm rounded-xl border border-subtle bg-surface p-5 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-section font-semibold text-primary">Add trade</h2>
          <button onClick={onClose} className="rounded p-1 text-tertiary hover:text-primary">
            <X className="size-4" />
          </button>
        </div>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-3">
            <label className="flex flex-col gap-1">
              <span className="text-micro text-secondary">Date</span>
              <input
                type="date"
                required
                value={form.trade_date}
                onChange={(e) => set("trade_date", e.target.value)}
                className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-micro text-secondary">Type</span>
              <select
                value={form.kind}
                onChange={(e) => set("kind", e.target.value)}
                className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
              >
                <option value="buy">Buy</option>
                <option value="sell">Sell</option>
                <option value="dividend">Dividend</option>
                <option value="deposit">Deposit</option>
                <option value="withdrawal">Withdrawal</option>
              </select>
            </label>
          </div>
          <label className="flex flex-col gap-1">
            <span className="text-micro text-secondary">Symbol</span>
            <input
              type="text"
              required
              placeholder="AAPL"
              value={form.symbol}
              onChange={(e) => set("symbol", e.target.value.toUpperCase())}
              className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary uppercase placeholder:normal-case placeholder:text-tertiary focus:outline-none focus:ring-1 focus:ring-brand"
              spellCheck={false}
              maxLength={12}
            />
          </label>
          <div className="grid grid-cols-3 gap-3">
            <label className="flex flex-col gap-1">
              <span className="text-micro text-secondary">Qty</span>
              <input
                type="number"
                required
                min={0.0001}
                step="any"
                value={form.quantity || ""}
                onChange={(e) => set("quantity", parseFloat(e.target.value) || 0)}
                className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-micro text-secondary">Price</span>
              <input
                type="number"
                required
                min={0}
                step="any"
                value={form.price || ""}
                onChange={(e) => set("price", parseFloat(e.target.value) || 0)}
                className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-micro text-secondary">Fees</span>
              <input
                type="number"
                min={0}
                step="any"
                value={form.fees || ""}
                onChange={(e) => set("fees", parseFloat(e.target.value) || 0)}
                className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
              />
            </label>
          </div>
          {mutation.isError && (
            <p className="text-micro text-down">Failed to save. Check the values and try again.</p>
          )}
          <div className="mt-1 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded px-3 py-1.5 text-dense text-secondary hover:text-primary"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={mutation.isPending}
              className="rounded-card bg-brand px-4 py-1.5 text-dense font-medium text-on-brand hover:opacity-90 disabled:opacity-50"
            >
              {mutation.isPending ? "Saving…" : "Save trade"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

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
  const [showAdd, setShowAdd] = useState(false);
  const { data, isLoading, error } = usePositions(portfolioId);

  if (isLoading) return <Skeleton className="h-64 w-full rounded" />;
  if (error) return <ErrorState detail="Could not load positions." />;

  const d = data?.data;
  if (!d) return <EmptyState title="No data" />;

  const positions = d.positions ?? [];

  return (
    <div className="flex flex-col gap-6">
      {showAdd && <AddTradeModal portfolioId={portfolioId} onClose={() => setShowAdd(false)} />}

      {/* Toolbar */}
      <div className="flex justify-end">
        <button
          onClick={() => setShowAdd(true)}
          className="flex items-center gap-1.5 rounded-card bg-brand px-3 py-1.5 text-dense font-medium text-on-brand hover:opacity-90"
        >
          <Plus className="size-3.5" />
          Add trade
        </button>
      </div>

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
                  "Symbol",
                  "Qty",
                  "Price",
                  "Mkt Value",
                  "Avg Cost",
                  "Cost Basis",
                  "Unrealized",
                  "Unreal %",
                  "Realized",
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
