// SPDX-License-Identifier: AGPL-3.0-or-later
/** Macro dashboard: yield curve, CPI, labor, credit (SM-40/41). */
import { CapabilityGate, EmptyState, Skeleton } from "@cerno/ui";

import { type MacroSeriesData } from "../lib/api/use-markets";

function fmt(v: number | null | undefined, decimals = 2): string {
  if (v == null) return "—";
  return v.toFixed(decimals);
}

function latestObs(obs: MacroSeriesData["observations"]): number | null {
  for (let i = obs.length - 1; i >= 0; i--) {
    const v = obs[i]?.value;
    if (v != null) return v;
  }
  return null;
}

function prevObs(obs: MacroSeriesData["observations"]): number | null {
  let found = 0;
  for (let i = obs.length - 1; i >= 0; i--) {
    const v = obs[i]?.value;
    if (v != null) {
      found++;
      if (found === 2) return v;
    }
  }
  return null;
}

interface MacroCardProps {
  label: string;
  value: number | null;
  prev: number | null;
  unit?: string;
  decimals?: number;
}

function MacroCard({ label, value, prev, unit = "", decimals = 2 }: MacroCardProps) {
  const delta = value != null && prev != null ? value - prev : null;
  const toneClass =
    delta == null ? "" : delta > 0 ? "text-up" : delta < 0 ? "text-down" : "";
  return (
    <div className="rounded-card border border-subtle bg-surface-2 p-3">
      <p className="text-micro text-secondary">{label}</p>
      <p className="tnum mt-1 text-xl font-bold text-primary">
        {value != null ? `${fmt(value, decimals)}${unit}` : "—"}
      </p>
      {delta != null && (
        <p className={`tnum mt-0.5 text-micro ${toneClass}`}>
          {delta >= 0 ? "+" : ""}
          {fmt(delta, decimals)}
          {unit} vs prior
        </p>
      )}
    </div>
  );
}

// Yield curve mini-chart (SVG sparkline)
interface YieldCurveProps {
  series: MacroSeriesData[];
}

const YIELD_MATURITIES = [
  { id: "DGS3MO", label: "3M" },
  { id: "DGS2", label: "2Y" },
  { id: "DGS5", label: "5Y" },
  { id: "DGS10", label: "10Y" },
  { id: "DGS30", label: "30Y" },
];

function YieldCurve({ series }: YieldCurveProps) {
  const byId = Object.fromEntries(series.map((s) => [s.series_id, s]));
  const points = YIELD_MATURITIES.map(({ id, label }) => ({
    label,
    value: latestObs(byId[id]?.observations ?? []),
  }));

  if (points.every((p) => p.value == null)) return null;

  const vals = points.map((p) => p.value ?? 0);
  const minV = Math.min(...vals.filter((v) => v > 0));
  const maxV = Math.max(...vals);
  const range = maxV - minV || 1;
  const W = 200;
  const H = 60;

  const toSvg = (v: number, i: number): [number, number] => [
    (i / (points.length - 1)) * W,
    H - ((v - minV) / range) * (H - 10) - 5,
  ];

  const pathD = points
    .map((p, i) => {
      const [px, py] = toSvg(p.value ?? minV, i);
      return `${i === 0 ? "M" : "L"} ${px} ${py}`;
    })
    .join(" ");

  return (
    <div className="rounded-card border border-subtle bg-surface-2 p-4">
      <p className="mb-3 text-dense font-semibold text-primary">Yield Curve</p>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-xs">
        <path d={pathD} fill="none" stroke="var(--color-brand)" strokeWidth="2" />
        {points.map((p, i) => {
          const [px, py] = toSvg(p.value ?? minV, i);
          return (
            <g key={p.label}>
              <circle cx={px} cy={py} r="3" fill="var(--color-brand)" />
              <text x={px} y={H} textAnchor="middle" fontSize="8" fill="var(--color-tertiary)">
                {p.label}
              </text>
              {p.value != null && (
                <text
                  x={px}
                  y={py - 5}
                  textAnchor="middle"
                  fontSize="8"
                  fill="var(--color-primary)"
                >
                  {fmt(p.value)}%
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

interface MacroDashboardProps {
  series: MacroSeriesData[];
  missingCapabilities: readonly string[];
  onAddKey?: (provider?: string) => void;
}

const MACRO_CARDS = [
  { id: "T10Y2Y", label: "10Y-2Y Spread", unit: "%" },
  { id: "T10Y3M", label: "10Y-3M Spread", unit: "%" },
  { id: "CPIAUCSL", label: "CPI", unit: "" },
  { id: "UNRATE", label: "Unemployment", unit: "%" },
  { id: "ICSA", label: "Initial Claims", unit: "", decimals: 0 },
  { id: "BAMLH0A0HYM2", label: "HY OAS", unit: "%" },
  { id: "BAMLC0A0CM", label: "IG OAS", unit: "%" },
  { id: "DCOILWTICO", label: "WTI Crude", unit: "", decimals: 2 },
  { id: "DTWEXBGS", label: "USD Index", unit: "", decimals: 2 },
];

export function MacroDashboard({ series, missingCapabilities, onAddKey }: MacroDashboardProps) {
  const byId = Object.fromEntries(series.map((s) => [s.series_id, s]));

  return (
    <CapabilityGate
      capability="macro.series"
      missing={missingCapabilities.includes("macro.series")}
      reason="Macro data requires a FRED API key (free). Add it in Settings → Providers."
      {...(onAddKey ? { onAddKey: () => onAddKey("fred") } : {})}
    >
      {series.length === 0 ? (
        <EmptyState
          title="No macro data"
          description="Add a free FRED API key in Settings → Providers to enable the macro dashboard."
        />
      ) : (
        <div className="flex flex-col gap-6">
          <YieldCurve series={series} />
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {MACRO_CARDS.map(({ id, label, unit, decimals = 2 }) => {
              const s = byId[id];
              if (!s) return null;
              const obs = s.observations;
              return (
                <MacroCard
                  key={id}
                  label={label}
                  value={latestObs(obs)}
                  prev={prevObs(obs)}
                  unit={unit}
                  decimals={decimals}
                />
              );
            })}
          </div>
        </div>
      )}
    </CapabilityGate>
  );
}

export function MacroDashboardSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <Skeleton className="h-36 w-full max-w-xs rounded-card" />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-20 w-full rounded-card" />
        ))}
      </div>
    </div>
  );
}
