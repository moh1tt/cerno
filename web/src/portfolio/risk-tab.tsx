// SPDX-License-Identifier: AGPL-3.0-or-later
import { EmptyState, ErrorState, Skeleton, StatGrid } from "@cerno/ui";

import { useExposure, useRisk } from "../lib/api/use-portfolio";

function pct(v: number | null | undefined, d = 2): string {
  if (v == null) return "—";
  return `${(v * 100).toFixed(d)}%`;
}

function num(v: number | null | undefined, d = 2): string {
  if (v == null) return "—";
  return v.toFixed(d);
}

function CorrelationMatrix({
  symbols,
  matrix,
}: {
  symbols: string[];
  matrix: number[][];
}) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-medium text-primary">Return correlation</h3>
      <div className="overflow-x-auto rounded-md border border-subtle">
        <table className="text-xs">
          <thead>
            <tr className="border-b border-subtle bg-surface-secondary">
              <th className="px-2 py-1 text-left text-secondary" />
              {symbols.map((s) => (
                <th key={s} className="px-2 py-1 text-right text-secondary">
                  {s}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {symbols.map((rowSym, i) => (
              <tr key={rowSym} className="border-b border-subtle hover:bg-hover">
                <td className="px-2 py-1 font-medium text-primary">{rowSym}</td>
                {(matrix[i] ?? []).map((rho, j) => (
                  <td
                    key={j}
                    className="tnum px-2 py-1 text-right"
                    style={{
                      color:
                        i === j
                          ? "var(--color-text-secondary)"
                          : rho > 0.5
                            ? "var(--color-up)"
                            : rho < -0.5
                              ? "var(--color-down)"
                              : "var(--color-text-primary)",
                    }}
                  >
                    {rho.toFixed(2)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FactorExposure({ portfolioId }: { portfolioId: number }) {
  const { data, isLoading, error } = useExposure(portfolioId);
  if (isLoading || error || !data?.data) return null;

  const d = data.data as {
    coverage?: number;
    weighted?: Record<string, number | null>;
    holdings?: Record<string, unknown>[];
  };

  const weighted = d.weighted ?? {};
  const labels: Record<string, string> = {
    cerno_score: "Cerno Score",
    momentum_pct: "Momentum",
    quality_pct: "Quality",
    value_pct: "Value",
    growth_pct: "Growth",
  };

  const items = Object.entries(labels).map(([key, label]) => ({
    label,
    value: weighted[key] != null ? num(weighted[key] as number, 1) : "—",
  }));

  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-medium text-primary">
        Factor exposure
        {d.coverage != null && (
          <span className="ml-2 text-xs font-normal text-secondary">
            ({pct(d.coverage, 0)} coverage)
          </span>
        )}
      </h3>
      <StatGrid items={items} columns={3} />
    </div>
  );
}

export function RiskTab({ portfolioId }: { portfolioId: number }) {
  const { data, isLoading, error } = useRisk(portfolioId);

  if (isLoading) return <Skeleton className="h-64 w-full rounded" />;
  if (error) return <ErrorState detail="Could not load risk metrics." />;

  const d = data?.data as
    | {
        annual_vol?: number | null;
        beta?: number | null;
        var_95?: number | null;
        var_99?: number | null;
        cvar_95?: number | null;
        n_days?: number | null;
        correlation?: { symbols: string[]; matrix: number[][] };
      }
    | undefined;

  if (!d || Object.keys(d).length === 0) {
    return (
      <EmptyState
        title="Insufficient data"
        description="Risk metrics require ≥20 trading days with market data."
      />
    );
  }

  const stats = [
    {
      label: "Annual vol",
      value: pct(d.annual_vol),
      definition: "Annualised standard deviation of daily portfolio returns.",
    },
    {
      label: "Beta",
      value: num(d.beta),
      definition: "Portfolio return sensitivity to SPY (market beta).",
    },
    {
      label: "VaR 95%",
      value: pct(d.var_95),
      definition: "Historical VaR: worst daily loss not exceeded 95% of trading days.",
    },
    {
      label: "VaR 99%",
      value: pct(d.var_99),
      definition: "Historical VaR at 99% confidence level.",
    },
    {
      label: "CVaR 95%",
      value: pct(d.cvar_95),
      definition: "Expected Shortfall: average loss in the worst 5% of trading days.",
    },
    {
      label: "Days in sample",
      value: d.n_days != null ? String(d.n_days) : "—",
    },
  ] as const;

  return (
    <div className="flex flex-col gap-6">
      <StatGrid items={stats} columns={3} />
      {d.correlation && d.correlation.symbols.length >= 2 && (
        <CorrelationMatrix symbols={d.correlation.symbols} matrix={d.correlation.matrix} />
      )}
      <FactorExposure portfolioId={portfolioId} />
    </div>
  );
}
