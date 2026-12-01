// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Backtester page (P3-04).
 * IC analysis + quantile portfolio for any factor or sub-metric.
 */
import { useState } from "react";

import { EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useBacktest, useBacktestFactors } from "../lib/api/use-backtest";
import { ICChart } from "./ic-chart";
import { QuantileChart } from "./quantile-chart";

type Tab = "ic" | "quantiles";

const TABS: { id: Tab; label: string }[] = [
  { id: "ic", label: "IC Decay" },
  { id: "quantiles", label: "Quantile Returns" },
];

function FactorPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  const { data: factors, isLoading } = useBacktestFactors();

  if (isLoading) {
    return <Skeleton className="h-9 w-56 rounded-md" />;
  }

  if (!factors?.length) {
    return <span className="text-bodytext-tertiary">No factors available</span>;
  }

  // Group by group
  const grouped: Record<string, typeof factors> = {};
  for (const f of factors) {
    if (!grouped[f.group]) grouped[f.group] = [];
    (grouped[f.group] as typeof factors).push(f);
  }

  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="rounded border border-subtle bg-canvas px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-accent"
    >
      {Object.entries(grouped).map(([group, items]) => (
        <optgroup key={group} label={group}>
          {items.map((f) => (
            <option key={f.id} value={f.id}>
              {f.label}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}

export function BacktestPage() {
  const { data: factors } = useBacktestFactors();
  const firstFactor = factors?.[0]?.id ?? "";

  const [factor, setFactor] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [costBps, setCostBps] = useState("10");
  const [runId, setRunId] = useState(0);
  const [submitted, setSubmitted] = useState<{
    factor: string; startDate?: string; endDate?: string; costBps: number;
  } | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("ic");

  const resolvedFactor = factor || firstFactor;

  const { data, isLoading, isError } = useBacktest(
    {
      factor: submitted?.factor ?? "",
      ...(submitted?.startDate ? { startDate: submitted.startDate } : {}),
      ...(submitted?.endDate ? { endDate: submitted.endDate } : {}),
      costBps: submitted?.costBps ?? 10,
    },
    submitted !== null,
    runId,
  );

  function handleRun(e: React.FormEvent) {
    e.preventDefault();
    if (!resolvedFactor) return;
    setSubmitted({
      factor: resolvedFactor,
      ...(startDate ? { startDate } : {}),
      ...(endDate ? { endDate } : {}),
      costBps: parseFloat(costBps) || 10,
    });
    setRunId((n) => n + 1);
  }

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6">
      {/* Header */}
      <div>
        <h1 className="text-section font-semibold text-primary">Factor Backtester</h1>
        <p className="mt-1 text-body text-secondary">
          IC analysis (Spearman rank correlation, Newey-West t-stat) and quantile portfolio
          returns. Research only — not investment advice.
        </p>
      </div>

      {/* Controls */}
      <form
        onSubmit={handleRun}
        className="flex flex-wrap items-end gap-3 rounded-card border border-subtle bg-surface-2 p-4"
      >
        <div className="flex flex-col gap-1">
          <label className="text-micro text-tertiary">Factor</label>
          <FactorPicker value={resolvedFactor} onChange={setFactor} />
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-micro text-tertiary">Start date</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="rounded border border-subtle bg-canvas px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-accent"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-micro text-tertiary">End date</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="rounded border border-subtle bg-canvas px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-accent"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-micro text-tertiary">Transaction cost (bps)</label>
          <input
            type="number"
            value={costBps}
            onChange={(e) => setCostBps(e.target.value)}
            min="0"
            max="100"
            step="1"
            className="w-24 rounded border border-subtle bg-canvas px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-accent"
          />
        </div>

        <button
          type="submit"
          className="rounded-button bg-accent px-4 py-2 text-dense font-medium text-accent-contrast hover:opacity-90 disabled:opacity-50"
          disabled={isLoading || !resolvedFactor}
        >
          {isLoading ? "Running…" : "Run"}
        </button>
      </form>

      {/* Missing capabilities notice */}
      {data?.missing_capabilities && data.missing_capabilities.length > 0 && (
        <div className="rounded-card border border-warn/30 bg-warn/10 px-4 py-3 text-dense text-warn">
          Missing data: {data.missing_capabilities.join(", ")}. Configure a factor provider to
          populate factor_score data.
        </div>
      )}

      {/* Loading */}
      {isLoading && (
        <div className="flex flex-col gap-4">
          <Skeleton className="h-48 w-full rounded-card" />
          <Skeleton className="h-64 w-full rounded-card" />
        </div>
      )}

      {/* Error */}
      {isError && (
        <ErrorState detail="Backtest failed. Check that factor_score data has been computed." />
      )}

      {/* Results */}
      {data && !isLoading && (
        <div className="flex flex-col gap-4">
          {/* Tab bar */}
          <div className="flex gap-1 rounded-lg border border-subtle bg-surface-2 p-1 w-fit">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id)}
                className={`rounded-button px-3 py-1.5 text-dense font-medium transition-colors ${
                  activeTab === t.id
                    ? "bg-surface text-primary shadow-sm"
                    : "text-secondary hover:text-primary"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {/* IC Decay tab */}
          {activeTab === "ic" && (
            data.ic.horizons.every((h) => h.n_obs === 0) ? (
              <EmptyState
                title="No data for this range"
                description={
                  submitted?.startDate || submitted?.endDate
                    ? "No factor scores exist for the selected date range. Try clearing the dates to see all available history."
                    : `No factor_score entries found for '${data.ic.factor}'. Run the factor computation job first.`
                }
              />
            ) : (
              <ICChart ic={data.ic} />
            )
          )}

          {/* Quantile returns tab */}
          {activeTab === "quantiles" && (
            <QuantileChart quantiles={data.quantiles} />
          )}
        </div>
      )}

      {/* Empty initial state */}
      {!data && !isLoading && !isError && (
        <EmptyState
          title="Select a factor and run"
          description="Choose a factor above and click Run to compute IC analysis and quantile portfolio returns."
        />
      )}
    </div>
  );
}
