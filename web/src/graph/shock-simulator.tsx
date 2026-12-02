// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Shock simulator panel (RG-5).
 * User inputs a shock % for the selected entity; results show implied impact
 * on every counterparty with a "priced in" comparison to actual recent returns.
 */
import { useState } from "react";

import { EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useSimulateShock } from "../lib/api/use-graph";

function pct(v: number, digits = 1): string {
  return `${v >= 0 ? "+" : ""}${(v * 100).toFixed(digits)}%`;
}

export function ShockSimulator({ ticker }: { ticker: string }) {
  const [shockInput, setShockInput] = useState("-10");
  const [submitted, setSubmitted] = useState("-10");
  const shockPct = parseFloat(submitted) / 100;

  const query = useSimulateShock(ticker, shockPct);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitted(shockInput);
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Controls */}
      <form onSubmit={handleSubmit} className="flex items-center gap-3">
        <label htmlFor="shock-pct" className="text-sm text-secondary">
          Shock {ticker} by
        </label>
        <div className="flex items-center gap-1">
          <input
            id="shock-pct"
            type="number"
            value={shockInput}
            onChange={(e) => setShockInput(e.target.value)}
            min="-99"
            max="99"
            step="1"
            className="w-24 rounded-md border border-border bg-input px-2 py-1 text-sm text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          />
          <span className="text-sm text-secondary">%</span>
        </div>
        <button
          type="submit"
          className="rounded-md bg-brand px-3 py-1 text-sm font-medium text-white hover:bg-brand/90"
        >
          Simulate
        </button>
      </form>

      {/* Results */}
      {query.isPending && <Skeleton className="h-64 w-full rounded-card" />}
      {query.isError && <ErrorState detail="Could not compute shock propagation." />}
      {query.isSuccess &&
        (() => {
          const { results } = query.data.data;
          if (!results.length) {
            return (
              <EmptyState
                title="No connected entities"
                description="Run 'Graph exposure precompute' or add more edges to the dataset."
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
                    <th className="px-3 py-2 text-right font-medium text-secondary">Implied Δ</th>
                    <th className="px-3 py-2 text-right font-medium text-secondary">Actual 5d</th>
                    <th className="px-3 py-2 font-medium text-secondary">Priced in?</th>
                  </tr>
                </thead>
                <tbody>
                  {results.map((r) => (
                    <tr key={r.node_id} className="border-t border-subtle hover:bg-surface-2">
                      <td className="px-3 py-2">
                        {r.ticker && (
                          <span className="mr-1.5 font-mono text-xs font-semibold text-brand">
                            {r.ticker}
                          </span>
                        )}
                        <span className="text-secondary">{r.name}</span>
                      </td>
                      <td className="px-3 py-2 text-tertiary">T{r.tier}</td>
                      <td className="tnum px-3 py-2 text-right text-secondary">
                        {(r.exposure * 100).toFixed(1)}%
                      </td>
                      <td
                        className={`tnum px-3 py-2 text-right font-medium ${
                          r.implied_impact >= 0 ? "text-up" : "text-down"
                        }`}
                      >
                        {pct(r.implied_impact)}
                      </td>
                      <td
                        className={`tnum px-3 py-2 text-right ${
                          r.actual_return == null
                            ? "text-tertiary"
                            : r.actual_return >= 0
                              ? "text-up"
                              : "text-down"
                        }`}
                      >
                        {r.actual_return != null ? pct(r.actual_return) : "—"}
                      </td>
                      <td className="px-3 py-2">
                        {r.priced_in == null ? (
                          <span className="text-tertiary">—</span>
                        ) : r.priced_in ? (
                          <span className="rounded-full bg-up/15 px-2 py-0.5 text-xs font-medium text-up">
                            Yes
                          </span>
                        ) : (
                          <span className="rounded-full bg-down/15 px-2 py-0.5 text-xs font-medium text-down">
                            No
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        })()}
    </div>
  );
}
