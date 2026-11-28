// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Lead-lag monitor panel (RG-7).
 * Shows rolling correlation and 30-day return divergence between the center entity
 * and its tier-1 counterparties. Largest divergences are highlighted.
 */
import { EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useLeadLag } from "../lib/api/use-graph";

const EDGE_TYPE_LABEL: Record<string, string> = {
  SUPPLIES: "Supplier",
  COMPETES_WITH: "Competitor",
  PARTNERS_WITH: "Partner",
  OWNS: "Subsidiary",
  INVESTS_IN: "Investment",
  LICENSES_FROM: "Licensor",
};

function pct(v: number): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
}

export function LeadLagPanel({ ticker }: { ticker: string }) {
  const query = useLeadLag(ticker);

  if (query.isPending) return <Skeleton className="h-48 w-full rounded-card" />;
  if (query.isError) return <ErrorState detail="Could not load lead-lag data." />;

  const { rows } = query.data.data;

  if (!rows.length) {
    return (
      <EmptyState
        title="No lead-lag data"
        description="Requires both price history and graph edges for connected tickers."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-card border border-subtle">
      <table className="w-full text-left text-dense">
        <thead className="border-b border-subtle bg-surface-2">
          <tr>
            <th className="px-3 py-2 font-medium text-secondary">Company</th>
            <th className="px-3 py-2 font-medium text-secondary">Relation</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Lead (days)</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Corr (60d)</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Divergence (30d)</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.peer_id} className="border-t border-subtle hover:bg-surface-2">
              <td className="px-3 py-2">
                {r.ticker && (
                  <span className="mr-1.5 font-mono text-xs font-semibold text-brand">
                    {r.ticker}
                  </span>
                )}
                <span className="max-w-[12rem] truncate text-secondary">{r.name}</span>
              </td>
              <td className="px-3 py-2 text-tertiary">
                {EDGE_TYPE_LABEL[r.relation] ?? r.relation}
              </td>
              <td className="tnum px-3 py-2 text-right">
                {r.lead_days === 0 ? (
                  <span className="text-tertiary">—</span>
                ) : (
                  <span className={r.lead_days > 0 ? "text-up" : "text-down"}>
                    {r.lead_days > 0 ? `+${r.lead_days}` : r.lead_days}d
                  </span>
                )}
              </td>
              <td className="tnum px-3 py-2 text-right text-secondary">
                {r.correlation.toFixed(2)}
              </td>
              <td
                className={`tnum px-3 py-2 text-right font-medium ${
                  Math.abs(r.divergence_pct) >= 5
                    ? r.divergence_pct >= 0
                      ? "text-up"
                      : "text-down"
                    : "text-secondary"
                }`}
              >
                {pct(r.divergence_pct)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="p-2 text-xs text-tertiary">
        Lead days: positive = peer moves before {ticker}; negative = {ticker} leads peer.
        Divergence &gt;5% highlighted.
      </p>
    </div>
  );
}
