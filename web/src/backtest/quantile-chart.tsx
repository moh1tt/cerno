// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Quantile portfolio cumulative returns chart + stats table (methodology §3).
 * Q5-Q1 spread, per-quantile CAGR/Sharpe/drawdown, turnover summary.
 */
import { type QuantileOut } from "../lib/api/use-backtest";

const QUANTILE_COLORS = [
  "text-down",         // Q1 (weakest signal)
  "text-warning",      // Q2
  "text-secondary",    // Q3
  "text-brand",        // Q4
  "text-up",           // Q5 (strongest signal)
] as const;

const QUANTILE_BG = [
  "bg-down",
  "bg-warning",
  "bg-surface-3",
  "bg-brand",
  "bg-up",
] as const;

function pct(v: number, digits = 1): string {
  return `${v >= 0 ? "+" : ""}${(v * 100).toFixed(digits)}%`;
}

function StatsTable({ quantiles }: { quantiles: QuantileOut }) {
  if (!quantiles.stats.length) return null;
  return (
    <div className="overflow-x-auto rounded-card border border-subtle">
      <table className="w-full text-left text-dense">
        <thead className="border-b border-subtle bg-surface-2">
          <tr>
            <th className="px-3 py-2 font-medium text-secondary">Quantile</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">CAGR</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Sharpe</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Ann. Vol</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Max DD</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">Obs</th>
          </tr>
        </thead>
        <tbody>
          {quantiles.stats.map((s) => (
            <tr key={s.quantile} className="border-t border-subtle hover:bg-surface-2">
              <td className="px-3 py-2">
                <span
                  className={`inline-flex h-5 w-5 items-center justify-center rounded-full text-xs font-bold text-white ${QUANTILE_BG[s.quantile - 1]}`}
                >
                  Q{s.quantile}
                </span>
              </td>
              <td
                className={`tnum px-3 py-2 text-right font-medium ${s.cagr >= 0 ? "text-up" : "text-down"}`}
              >
                {pct(s.cagr)}
              </td>
              <td
                className={`tnum px-3 py-2 text-right ${s.sharpe >= 0.5 ? "text-up" : s.sharpe < 0 ? "text-down" : "text-secondary"}`}
              >
                {s.sharpe.toFixed(2)}
              </td>
              <td className="tnum px-3 py-2 text-right text-secondary">
                {pct(s.annualised_vol)}
              </td>
              <td className="tnum px-3 py-2 text-right text-down">
                -{pct(s.max_drawdown)}
              </td>
              <td className="tnum px-3 py-2 text-right text-tertiary">{s.n_obs}</td>
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t border-subtle bg-surface-2">
          <tr>
            <td className="px-3 py-2 text-xs text-tertiary" colSpan={6}>
              Q5-Q1 spread Sharpe: {quantiles.spread_sharpe.toFixed(2)} · Universe:{" "}
              {quantiles.n_securities} securities
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

function CumulativeChart({ quantiles }: { quantiles: QuantileOut }) {
  if (!quantiles.series.length) return null;

  const nQ = 5;
  const all_vals = quantiles.series.flatMap((pt) =>
    Object.values(pt.cumulative).map((v) => v),
  );
  const minV = Math.min(...all_vals, 0);
  const maxV = Math.max(...all_vals, 0.01);
  const range = maxV - minV;

  const H = 180;
  const W_STEP = Math.max(2, Math.floor(600 / quantiles.series.length));
  const W = W_STEP * quantiles.series.length;

  const toY = (v: number) => H - ((v - minV) / range) * H;

  // Build SVG path for each quantile
  const paths = Array.from({ length: nQ }, (_, qi) => {
    const q = qi + 1;
    const pts = quantiles.series.map((pt, i) => {
      const x = i * W_STEP;
      const y = toY(pt.cumulative[String(q)] ?? 0);
      return `${x},${y}`;
    });
    return pts.join(" L ");
  });

  const zeroY = toY(0);

  const SVG_COLORS = [
    "#ef4444", // Q1 red
    "#f97316", // Q2 orange
    "#94a3b8", // Q3 slate
    "#3b82f6", // Q4 blue
    "#22c55e", // Q5 green
  ];

  return (
    <div className="rounded-card border border-subtle p-4">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-sm font-medium text-primary">Cumulative Returns by Quantile</span>
        <div className="flex gap-3">
          {Array.from({ length: nQ }, (_, i) => (
            <span key={i + 1} className="flex items-center gap-1 text-xs text-secondary">
              <span
                className="inline-block h-2 w-4 rounded-sm"
                style={{ background: SVG_COLORS[i] }}
              />
              Q{i + 1}
            </span>
          ))}
        </div>
      </div>
      <div className="overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          className="h-44 w-full"
          style={{ minWidth: 300 }}
        >
          {/* Zero line */}
          <line x1={0} y1={zeroY} x2={W} y2={zeroY} stroke="#475569" strokeWidth={0.5} />
          {/* Quantile paths */}
          {paths.map((d, i) => (
            <polyline
              key={i}
              points={d}
              fill="none"
              stroke={SVG_COLORS[i]}
              strokeWidth={i === 4 || i === 0 ? 2 : 1}
              opacity={i === 4 || i === 0 ? 1 : 0.6}
            />
          ))}
        </svg>
      </div>
    </div>
  );
}

function TurnoverSummary({ quantiles }: { quantiles: QuantileOut }) {
  if (!quantiles.turnover.length) return null;
  const turns = quantiles.turnover.map((t) => t.turnover);
  const avgTurn = turns.reduce((a, b) => a + b, 0) / turns.length;
  const costs = quantiles.turnover.map((t) => t.cost_bps);
  const avgCost = costs.reduce((a, b) => a + b, 0) / costs.length;
  return (
    <div className="rounded-card border border-subtle p-4">
      <div className="mb-2 text-sm font-medium text-primary">Turnover & Costs</div>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <div className="text-xs text-tertiary">Avg. monthly turnover</div>
          <div className="tnum text-sm font-semibold text-primary">
            {(avgTurn * 100).toFixed(1)}%
          </div>
        </div>
        <div>
          <div className="text-xs text-tertiary">Est. round-trip cost (avg)</div>
          <div className="tnum text-sm font-semibold text-secondary">
            {avgCost.toFixed(1)} bps
          </div>
        </div>
      </div>
    </div>
  );
}

export function QuantileChart({ quantiles }: { quantiles: QuantileOut }) {
  if (!quantiles.series.length) {
    return (
      <div className="rounded-card border border-subtle p-6 text-center text-sm text-tertiary">
        No quantile data — factor_score table may be empty.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <CumulativeChart quantiles={quantiles} />
      <StatsTable quantiles={quantiles} />
      <TurnoverSummary quantiles={quantiles} />
    </div>
  );
}
