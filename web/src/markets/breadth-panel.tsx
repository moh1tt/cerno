// SPDX-License-Identifier: AGPL-3.0-or-later
/** Market breadth indicators panel (SM-20). */
import { EmptyState, Skeleton } from "@cerno/ui";

import { type BreadthData } from "../lib/api/use-markets";

function pct(v: number | null | undefined): string {
  if (v == null) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

function num(v: number | null | undefined): string {
  if (v == null) return "—";
  return v.toLocaleString();
}

function tone(v: number | null | undefined): string {
  if (v == null) return "text-secondary";
  if (v >= 0.6) return "text-up";
  if (v <= 0.4) return "text-down";
  return "text-primary";
}

interface BreadthStatProps {
  label: string;
  value: string;
  className?: string;
  description?: string;
}

function BreadthStat({ label, value, className, description }: BreadthStatProps) {
  return (
    <div className="rounded-card border border-subtle bg-surface-2 p-4">
      <p className="text-dense text-secondary">{label}</p>
      <p className={`tnum mt-1 text-2xl font-bold ${className ?? "text-primary"}`}>{value}</p>
      {description && <p className="mt-1 text-micro text-tertiary">{description}</p>}
    </div>
  );
}

interface BreadthPanelProps {
  data: BreadthData;
}

export function BreadthPanel({ data }: BreadthPanelProps) {
  if (!data.as_of) {
    return (
      <EmptyState
        title="No breadth data yet"
        description="Breadth metrics are computed after market close by the compute_breadth job."
      />
    );
  }

  const adRatio =
    data.advances != null && data.declines != null && data.advances + data.declines > 0
      ? data.advances / (data.advances + data.declines)
      : null;

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <BreadthStat
          label="% Above 50 DMA"
          value={pct(data.pct_above_50)}
          className={tone(data.pct_above_50)}
          description="% of tracked stocks above 50-day moving average"
        />
        <BreadthStat
          label="% Above 200 DMA"
          value={pct(data.pct_above_200)}
          className={tone(data.pct_above_200)}
          description="% of tracked stocks above 200-day moving average"
        />
        <BreadthStat
          label="Advances"
          value={num(data.advances)}
          className="text-up"
          description="Stocks closing higher than prior session"
        />
        <BreadthStat
          label="Declines"
          value={num(data.declines)}
          className="text-down"
          description="Stocks closing lower than prior session"
        />
        {adRatio != null && (
          <BreadthStat
            label="Adv / (Adv+Dec)"
            value={pct(adRatio)}
            className={tone(adRatio)}
            description="Advance-decline ratio for the session"
          />
        )}
        {data.ad_line != null && (
          <BreadthStat
            label="A-D Line"
            value={data.ad_line.toLocaleString(undefined, { maximumFractionDigits: 0 })}
            className={data.ad_line >= 0 ? "text-up" : "text-down"}
            description="Cumulative advance-decline line"
          />
        )}
        {data.mcclellan_osc != null && (
          <BreadthStat
            label="McClellan Osc."
            value={data.mcclellan_osc.toFixed(0)}
            className={data.mcclellan_osc > 0 ? "text-up" : "text-down"}
            description="19-day vs 39-day EMA of daily net advances"
          />
        )}
      </div>
      <p className="text-micro text-tertiary">As of {data.as_of}</p>
    </div>
  );
}

export function BreadthPanelSkeleton() {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {Array.from({ length: 6 }, (_, i) => (
        <Skeleton key={i} className="h-24 w-full rounded-card" />
      ))}
    </div>
  );
}
