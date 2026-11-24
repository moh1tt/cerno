// SPDX-License-Identifier: AGPL-3.0-or-later
/** Cerno Snapshot card (EQ-2): three insights from deterministic templates, each linked to
 * the tab that shows its evidence. */
import { ArrowRight, Minus, TrendingDown, TrendingUp } from "lucide-react";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  SkeletonText,
  Tooltip,
  cn,
} from "@cerno/ui";

import { type Insight, useMetrics, useSnapshot } from "../lib/api/use-security";
import { TABS } from "./tabs";

const TONE = {
  positive: { icon: TrendingUp, label: "Positive", className: "text-up" },
  negative: { icon: TrendingDown, label: "Negative", className: "text-down" },
  neutral: { icon: Minus, label: "Neutral", className: "text-secondary" },
} as const;

function evidenceLabel(insight: Insight): string {
  const tab = TABS.find((t) => t.id === insight.evidence.tab);
  if (insight.evidence.tab === "overview") return "Key stats";
  return tab?.label ?? insight.evidence.tab;
}

export function SnapshotCard({
  symbol,
  enabled,
  onEvidence,
}: {
  symbol: string;
  enabled: boolean;
  onEvidence: (insight: Insight) => void;
}) {
  const query = useSnapshot(symbol, enabled);
  const metrics = useMetrics();
  const data = query.data?.data;
  const missing = query.data?.meta?.missing_capabilities ?? [];
  return (
    <section
      aria-labelledby="snapshot"
      className="rounded-card border border-subtle bg-surface p-4"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 id="snapshot" className="text-body font-semibold text-primary">
          Cerno Snapshot
        </h2>
        {data?.as_of && (
          <FreshnessBadge freshness={{ kind: "asof", at: new Date(`${data.as_of}T21:00:00Z`) }} />
        )}
      </div>
      {query.isPending || !enabled ? (
        <SkeletonText lines={3} />
      ) : query.isError ? (
        <ErrorState
          title="Snapshot didn't load"
          detail="The insights request failed."
          onRetry={() => void query.refetch()}
        />
      ) : missing.includes("bars.daily") && !data?.insights.length ? (
        <CapabilityGate missing capability="bars.daily" reason="Insights need price history." />
      ) : !data?.insights.length ? (
        <EmptyState
          title="Nothing stands out yet"
          description="Insights appear once there is enough price history or a recent filing to compare."
        />
      ) : (
        <ul className="flex flex-col gap-2">
          {data.insights.map((insight) => {
            const tone = TONE[insight.tone];
            const Icon = tone.icon;
            const metric = insight.evidence.metric
              ? metrics.data?.[insight.evidence.metric]
              : undefined;
            return (
              <li key={insight.id} className="flex items-start gap-3">
                <span className={cn("mt-0.5 shrink-0", tone.className)}>
                  <Icon aria-label={tone.label} className="size-4" />
                </span>
                <p className="min-w-0 flex-1 text-body text-primary">
                  {metric ? (
                    <Tooltip
                      content={
                        <span className="flex max-w-72 flex-col gap-1">
                          <span>
                            {metric.label}: {metric.description}
                          </span>
                          <span className="font-mono text-micro text-tertiary">
                            {metric.formula}
                          </span>
                        </span>
                      }
                    >
                      <span
                        tabIndex={0}
                        className="underline decoration-subtle decoration-dotted underline-offset-4"
                      >
                        {insight.text}
                      </span>
                    </Tooltip>
                  ) : (
                    insight.text
                  )}
                </p>
                <button
                  type="button"
                  onClick={() => onEvidence(insight)}
                  className="inline-flex shrink-0 items-center gap-1 text-dense text-accent hover:underline"
                >
                  {evidenceLabel(insight)}
                  <ArrowRight aria-hidden className="size-3" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-3 text-micro text-tertiary">
        Generated from prices and filings by fixed rules, not advice.
      </p>
    </section>
  );
}
