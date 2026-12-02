// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Markets page (SM-1..SM-3, SM-20..SM-32): heatmap, movers, breadth, factor monitor.
 */
import { useCallback, useState } from "react";
import { useNavigate } from "@tanstack/react-router";

import { CapabilityGate, EmptyState, ErrorState, Skeleton } from "@cerno/ui";

import { useBreadth, useFactorMonitor, useHeatmap, useMovers } from "../lib/api/use-markets";
import { BreadthPanel, BreadthPanelSkeleton } from "./breadth-panel";
import { FactorMonitor, FactorMonitorSkeleton } from "./factor-monitor";
import { Heatmap } from "./heatmap";

type Tab = "heatmap" | "movers" | "breadth" | "factors";

const TABS: { id: Tab; label: string }[] = [
  { id: "heatmap", label: "Heatmap" },
  { id: "movers", label: "Movers" },
  { id: "breadth", label: "Breadth" },
  { id: "factors", label: "Factor Monitor" },
];

type Period = "1d" | "1w" | "1m" | "3m" | "ytd" | "1y";
type MoverKind = "gainers" | "losers" | "active";

// ---- Movers tab -------------------------------------------------------------

function MoversTab() {
  const [kind, setKind] = useState<MoverKind>("gainers");
  const query = useMovers(kind);
  const KINDS: { id: MoverKind; label: string }[] = [
    { id: "gainers", label: "Gainers" },
    { id: "losers", label: "Losers" },
    { id: "active", label: "Unusual Volume" },
  ];

  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-2">
        {KINDS.map((k) => (
          <button
            key={k.id}
            onClick={() => setKind(k.id)}
            className={`rounded px-3 py-1 text-dense font-medium transition-colors ${
              kind === k.id
                ? "bg-brand text-on-brand"
                : "text-secondary hover:bg-surface-3 hover:text-primary"
            }`}
          >
            {k.label}
          </button>
        ))}
      </div>
      {query.isPending && <Skeleton className="h-64 w-full rounded-card" />}
      {query.isError && <ErrorState detail="Could not load movers." />}
      {query.isSuccess &&
        (() => {
          const movers = query.data.data.movers;
          if (!movers.length) {
            return (
              <EmptyState title="No movers" description="Price data syncs after market close." />
            );
          }
          return (
            <div className="overflow-x-auto rounded-card border border-subtle">
              <table className="w-full text-left text-dense">
                <thead className="border-b border-subtle bg-surface-2">
                  <tr>
                    <th className="px-3 py-2 font-medium text-secondary">Ticker</th>
                    <th className="px-3 py-2 font-medium text-secondary">Name</th>
                    <th className="px-3 py-2 font-medium text-secondary">Sector</th>
                    <th className="px-3 py-2 text-right font-medium text-secondary">Price</th>
                    <th className="px-3 py-2 text-right font-medium text-secondary">Chg%</th>
                    {kind === "active" && (
                      <th className="px-3 py-2 text-right font-medium text-secondary">Vol ratio</th>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {movers.map((m) => (
                    <tr key={m.ticker} className="border-t border-subtle hover:bg-surface-2">
                      <td className="px-3 py-2 font-mono font-semibold text-primary">{m.ticker}</td>
                      <td className="max-w-[12rem] truncate px-3 py-2 text-secondary">{m.name}</td>
                      <td className="px-3 py-2 text-tertiary">{m.sector ?? "—"}</td>
                      <td className="tnum px-3 py-2 text-right text-secondary">
                        {m.price != null ? `$${m.price.toFixed(2)}` : "—"}
                      </td>
                      <td
                        className={`tnum px-3 py-2 text-right font-medium ${
                          (m.pct_chg ?? 0) >= 0 ? "text-up" : "text-down"
                        }`}
                      >
                        {m.pct_chg != null
                          ? `${m.pct_chg >= 0 ? "+" : ""}${(m.pct_chg * 100).toFixed(2)}%`
                          : "—"}
                      </td>
                      {kind === "active" && (
                        <td className="tnum px-3 py-2 text-right text-secondary">
                          {m.volume_ratio != null ? `${m.volume_ratio.toFixed(1)}×` : "—"}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        })()}
    </div>
  );
}

// ---- Page root --------------------------------------------------------------

export function MarketsPage() {
  const [tab, setTab] = useState<Tab>("heatmap");
  const [period, setPeriod] = useState<Period>("1d");
  const navigate = useNavigate();
  const addKey = useCallback(
    (provider?: string) =>
      void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} }),
    [navigate],
  );

  const heatmapQuery = useHeatmap(period);
  const breadthQuery = useBreadth();
  const factorQuery = useFactorMonitor();

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
      <div className="flex items-center gap-2">
        <h1 className="text-section font-semibold text-primary">Markets</h1>
      </div>

      {/* Tab navigation */}
      <div className="flex gap-1 border-b border-subtle">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`border-b-2 px-3 py-2 text-dense font-medium transition-colors ${
              tab === t.id
                ? "border-brand text-primary"
                : "border-transparent text-secondary hover:text-primary"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Heatmap */}
      {tab === "heatmap" && (
        <CapabilityGate
          capability="bars.daily"
          missing={(heatmapQuery.data?.meta?.missing_capabilities ?? []).includes("bars.daily")}
          reason="Heatmap requires daily price data. Add a provider key in Settings."
          onAddKey={addKey}
        >
          {heatmapQuery.isPending && <Skeleton className="aspect-video w-full rounded-card" />}
          {heatmapQuery.isError && <ErrorState detail="Could not load heatmap data." />}
          {heatmapQuery.isSuccess && heatmapQuery.data.data.tiles.length === 0 && (
            <EmptyState
              title="No heatmap data"
              description="Run the Setup Wizard (Settings → Setup) to load price data, or wait for the daily sync after market close."
            />
          )}
          {heatmapQuery.isSuccess && heatmapQuery.data.data.tiles.length > 0 && (
            <Heatmap
              tiles={heatmapQuery.data.data.tiles}
              period={period}
              onPeriodChange={setPeriod}
            />
          )}
        </CapabilityGate>
      )}

      {/* Movers */}
      {tab === "movers" && <MoversTab />}

      {/* Breadth */}
      {tab === "breadth" && (
        <>
          {breadthQuery.isPending && <BreadthPanelSkeleton />}
          {breadthQuery.isError && <ErrorState detail="Could not load breadth data." />}
          {breadthQuery.isSuccess && <BreadthPanel data={breadthQuery.data.data} />}
        </>
      )}

      {/* Factor Monitor */}
      {tab === "factors" && (
        <>
          {factorQuery.isPending && <FactorMonitorSkeleton />}
          {factorQuery.isError && <ErrorState detail="Could not load factor return data." />}
          {factorQuery.isSuccess && <FactorMonitor series={factorQuery.data.data.series} />}
        </>
      )}
    </div>
  );
}
