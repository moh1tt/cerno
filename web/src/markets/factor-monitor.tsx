// SPDX-License-Identifier: AGPL-3.0-or-later
/** Factor long-short return monitor (SM-30). */
import { DeltaBadge, EmptyState, Skeleton } from "@cerno/ui";

import { type FactorReturnSeries } from "../lib/api/use-markets";

const FACTOR_LABELS: Record<string, string> = {
  momentum: "Momentum",
  low_vol: "Low Volatility",
  size: "Size",
  value: "Value",
  quality: "Quality",
  growth: "Growth",
};

function cumRet(rets: (number | null)[]): number | null {
  let prod = 1;
  for (const r of rets) {
    if (r != null) prod *= 1 + r;
  }
  return rets.some((r) => r != null) ? prod - 1 : null;
}

function lastN(arr: (number | null)[], n: number): (number | null)[] {
  return arr.slice(-n);
}

interface FactorMonitorProps {
  series: FactorReturnSeries[];
}

export function FactorMonitor({ series }: FactorMonitorProps) {
  if (!series.length) {
    return (
      <EmptyState
        title="No factor return data"
        description="Factor L/S returns are computed by the nightly compute_factor_returns job."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-card border border-subtle">
      <table className="w-full text-left text-dense">
        <thead className="border-b border-subtle bg-surface-2">
          <tr>
            <th className="px-3 py-2 font-medium text-secondary">Factor</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">1D L/S</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">1M L/S</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">3M L/S</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">YTD L/S</th>
            <th className="px-3 py-2 text-right font-medium text-secondary">1Y L/S</th>
          </tr>
        </thead>
        <tbody>
          {series.map((s) => {
            const ls = s.ls_returns;
            const last1d = ls.at(-1);
            const cum1m = cumRet(lastN(ls, 22));
            const cum3m = cumRet(lastN(ls, 63));
            const cumYtd = cumRet(ls); // approximation: use full window (≤252d)
            const cum1y = cumRet(lastN(ls, 252));
            return (
              <tr key={s.factor} className="border-t border-subtle hover:bg-surface-2">
                <td className="px-3 py-2 font-medium text-primary">
                  {FACTOR_LABELS[s.factor] ?? s.factor}
                </td>
                {[last1d, cum1m, cum3m, cumYtd, cum1y].map((v, i) => (
                  <td key={i} className="px-3 py-2 text-right tnum">
                    <DeltaBadge value={v != null ? v * 100 : null} kind="absolute" digits={2} />
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function FactorMonitorSkeleton() {
  return (
    <div className="rounded-card border border-subtle">
      <div className="flex gap-3 border-b border-subtle bg-surface-2 px-3 py-2">
        {["Factor", "1D", "1M", "3M", "YTD", "1Y"].map((l) => (
          <Skeleton key={l} className="h-4 w-10 rounded" />
        ))}
      </div>
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="flex gap-3 border-t border-subtle px-3 py-2">
          <Skeleton className="h-4 w-24 rounded" />
          {Array.from({ length: 5 }, (__, j) => (
            <Skeleton key={j} className="h-4 w-14 rounded" />
          ))}
        </div>
      ))}
    </div>
  );
}
