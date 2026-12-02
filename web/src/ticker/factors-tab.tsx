// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Factors tab (P2-03, EQ-100): Cerno Score + six composite factor cards, each with
 * cross-sectional percentile bars and sub-metric breakdowns.
 */
import { useNavigate } from "@tanstack/react-router";
import { useCallback } from "react";

import {
  CapabilityGate,
  DeltaBadge,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  PercentileBar,
  Skeleton,
  Tooltip,
  TooltipProvider,
  cn,
  formatCompact,
  formatNumber,
  formatSigned,
} from "@cerno/ui";

import { type FactorData, type SubMetricData, useFactors } from "../lib/api/use-factors";

// ---- Helpers ----------------------------------------------------------------

function pct(v: number | null | undefined): number | null {
  return v == null ? null : Math.round(v * 100);
}

function fmtRaw(value: number | null | undefined): string {
  if (value == null) return "—";
  const abs = Math.abs(value);
  if (abs >= 1e9) return formatCompact(value, 1);
  if (abs >= 1 || abs === 0) return formatNumber(value, 2);
  return formatSigned(value * 100, 2) + "%";
}

// ---- Sub-metric row ---------------------------------------------------------

function SubMetricRow({ m }: { m: SubMetricData }) {
  return (
    <tr className="border-t border-subtle">
      <td className="py-1.5 pr-3 align-middle">
        <Tooltip content={m.formula ?? m.label}>
          <span className="cursor-help text-dense text-secondary">{m.label}</span>
        </Tooltip>
      </td>
      <td className="tnum py-1.5 pr-3 text-right align-middle text-dense text-secondary">
        {fmtRaw(m.value)}
      </td>
      <td className="tnum py-1.5 pr-3 text-right align-middle text-dense">
        <DeltaBadge value={m.z} kind="absolute" digits={2} />
      </td>
      <td className="py-1.5 w-32 align-middle">
        <PercentileBar value={pct(m.pct_universe)} showValue={false} className="min-w-0" />
      </td>
      <td className="tnum py-1.5 w-8 text-right align-middle text-dense text-tertiary">
        {m.pct_universe != null ? Math.round(m.pct_universe * 100) : "—"}
      </td>
    </tr>
  );
}

// ---- Factor card ------------------------------------------------------------

function FactorCard({ factor }: { factor: FactorData }) {
  const p = pct(factor.pct_universe);
  return (
    <div className="rounded-card border border-subtle bg-surface-2 p-4">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <Tooltip content={factor.description}>
          <h3 className="cursor-help text-md font-semibold text-primary">{factor.label}</h3>
        </Tooltip>
        <span className="tnum shrink-0 text-dense text-tertiary">
          {p != null ? `${p}th pct` : "—"}
        </span>
      </div>
      <PercentileBar value={p} className="mb-4" showValue={false} />

      {factor.sub_metrics.length > 0 && (
        <table className="w-full text-left">
          <thead>
            <tr>
              <th className="pb-1 text-micro font-medium text-tertiary">Sub-metric</th>
              <th className="pb-1 text-right text-micro font-medium text-tertiary">Raw</th>
              <th className="pb-1 text-right text-micro font-medium text-tertiary">Z</th>
              <th className="pb-1 text-micro font-medium text-tertiary" colSpan={2}>
                Universe %ile
              </th>
            </tr>
          </thead>
          <tbody>
            {factor.sub_metrics.map((m) => (
              <SubMetricRow key={m.id} m={m} />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

// ---- Cerno Score banner -----------------------------------------------------

function CernoScoreBanner({ score }: { score: number | null | undefined }) {
  const rounded = score != null ? Math.round(score) : null;
  const tone =
    rounded == null
      ? "text-secondary"
      : rounded >= 70
        ? "text-up"
        : rounded <= 30
          ? "text-down"
          : "text-primary";
  return (
    <div className="flex items-center gap-6 rounded-card border border-subtle bg-surface-2 px-6 py-4">
      <div className="flex flex-col items-center gap-1">
        <span className={cn("tnum text-5xl font-bold tabular-nums leading-none", tone)}>
          {rounded ?? "—"}
        </span>
        <span className="text-micro text-tertiary">/ 100</span>
      </div>
      <div className="flex-1">
        <div className="mb-1.5 text-md font-semibold text-primary">Cerno Score</div>
        <PercentileBar value={rounded} showValue={false} />
        <p className="mt-2 text-dense text-tertiary">
          Quality-tilted composite of six factor scores, scaled 0–100. Descriptive only — not a
          recommendation.
        </p>
      </div>
    </div>
  );
}

// ---- Loading skeleton -------------------------------------------------------

function FactorsSkeleton() {
  return (
    <div className="flex flex-col gap-4">
      <Skeleton className="h-24 w-full rounded-card" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="h-48 w-full rounded-card" />
        ))}
      </div>
    </div>
  );
}

// ---- Tab root ---------------------------------------------------------------

interface FactorsTabProps {
  symbol: string;
  missingCapabilities: readonly string[];
}

export function FactorsTab({ symbol, missingCapabilities }: FactorsTabProps) {
  const navigate = useNavigate();
  const query = useFactors(symbol);
  const addKey = useCallback(
    (provider?: string) =>
      void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} }),
    [navigate],
  );

  return (
    <TooltipProvider>
      <div className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-section font-semibold text-primary">Factors</h2>
          {query.data?.data.as_of && (
            <FreshnessBadge
              freshness={{ kind: "asof", at: new Date(`${query.data.data.as_of}T21:00:00Z`) }}
            />
          )}
        </div>

        <CapabilityGate
          capability="factors.scores"
          missing={missingCapabilities.includes("factors.scores")}
          reason="Factor scores require price history. Run the factor engine job after the daily bar sync."
          onAddKey={addKey}
        >
          {query.isPending && <FactorsSkeleton />}
          {query.isError && <ErrorState detail="Could not load factor scores." />}
          {query.isSuccess &&
            (() => {
              const page = query.data.data;
              if (!page.as_of) {
                return (
                  <EmptyState
                    title="No factor scores yet"
                    description="Scores are computed after market close."
                  />
                );
              }
              return (
                <div className="flex flex-col gap-4">
                  <CernoScoreBanner score={page.cerno_score} />
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    {page.factors.map((f) => (
                      <FactorCard key={f.id} factor={f} />
                    ))}
                  </div>
                </div>
              );
            })()}
        </CapabilityGate>
      </div>
    </TooltipProvider>
  );
}
