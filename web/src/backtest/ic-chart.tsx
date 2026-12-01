// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * IC decay chart + summary stats table (methodology §3).
 * Shows mean IC, IC IR, t-stat for each horizon (5d / 21d / 63d).
 */
import { type ICHorizon, type ICOut } from "../lib/api/use-backtest";

const HORIZON_LABELS: Record<number, string> = {
  5: "5d (1W)",
  21: "21d (1M)",
  63: "63d (3M)",
};

function tColor(t: number): string {
  if (Math.abs(t) >= 2.0) return "text-up";
  if (Math.abs(t) >= 1.5) return "text-warn";
  return "text-secondary";
}

function icColor(ic: number): string {
  if (Math.abs(ic) >= 0.05) return ic >= 0 ? "text-up" : "text-down";
  return "text-secondary";
}

function HorizonBar({ horizon }: { horizon: ICHorizon }) {
  if (!horizon.series.length) {
    return (
      <div className="rounded-card border border-subtle p-4 text-center text-bodytext-tertiary">
        No data for {HORIZON_LABELS[horizon.horizon] ?? `${horizon.horizon}d`}
      </div>
    );
  }

  // Mini bar chart of IC series — just colored bars from -1 to +1 baseline
  const maxAbs = Math.max(...horizon.series.map((p) => Math.abs(p.ic)), 0.01);
  const scale = 60 / maxAbs; // px per unit

  return (
    <div className="rounded-card border border-subtle p-4">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-bodyfont-medium text-primary">
          {HORIZON_LABELS[horizon.horizon] ?? `${horizon.horizon}d`}
        </span>
        <span className="text-microtext-tertiary">{horizon.n_obs} obs</span>
      </div>

      {/* IC bar mini chart */}
      <div className="mb-4 flex h-16 items-end gap-px overflow-hidden">
        {horizon.series.map((pt) => {
          const h = Math.abs(pt.ic) * scale;
          const isPos = pt.ic >= 0;
          return (
            <div
              key={pt.date}
              className="flex flex-1 flex-col items-center"
              title={`${pt.date}: IC=${pt.ic.toFixed(4)}`}
            >
              {isPos ? (
                <>
                  <div
                    className="w-full bg-up/60"
                    style={{ height: `${h}px` }}
                  />
                  <div className="w-full" style={{ height: `${60 - h}px` }} />
                </>
              ) : (
                <>
                  <div className="w-full" style={{ height: `${60 - h}px` }} />
                  <div
                    className="w-full bg-down/60"
                    style={{ height: `${h}px` }}
                  />
                </>
              )}
            </div>
          );
        })}
      </div>

      {/* Summary row */}
      <div className="grid grid-cols-3 gap-2 border-t border-subtle pt-3">
        <div>
          <div className="text-microtext-tertiary">Mean IC</div>
          <div className={`tnum text-bodyfont-semibold ${icColor(horizon.mean_ic)}`}>
            {horizon.mean_ic.toFixed(4)}
          </div>
        </div>
        <div>
          <div className="text-microtext-tertiary">IC IR</div>
          <div className={`tnum text-bodyfont-semibold ${icColor(horizon.ic_ir)}`}>
            {horizon.ic_ir.toFixed(2)}
          </div>
        </div>
        <div>
          <div className="text-microtext-tertiary">t-stat (NW)</div>
          <div className={`tnum text-bodyfont-semibold ${tColor(horizon.t_stat)}`}>
            {horizon.t_stat.toFixed(2)}
          </div>
        </div>
      </div>
    </div>
  );
}

export function ICChart({ ic }: { ic: ICOut }) {
  return (
    <div className="flex flex-col gap-4">
      <div className="text-bodytext-secondary">
        IC = Spearman rank correlation of factor z-score vs. forward return. |IC| ≥ 0.05 is
        considered meaningful. t-stat ≥ 2.0 (Newey-West) indicates statistical significance.
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {ic.horizons.map((h) => (
          <HorizonBar key={h.horizon} horizon={h} />
        ))}
      </div>
    </div>
  );
}
