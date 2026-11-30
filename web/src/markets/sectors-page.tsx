// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Sectors page (SM-10, SM-11, SM-40/41): sector matrix, RRG, macro dashboard.
 */
import { useCallback, useState } from "react";
import { useNavigate } from "@tanstack/react-router";

import { ErrorState } from "@cerno/ui";

import { useMacroDashboard, useSectorsPerformance, useSectorsRRG } from "../lib/api/use-markets";
import { MacroDashboard, MacroDashboardSkeleton } from "./macro-dashboard";
import { RRGChart, RRGChartSkeleton } from "./rrg-chart";
import { SectorMatrix, SectorMatrixSkeleton } from "./sector-matrix";

type Tab = "matrix" | "rrg" | "macro";

const TABS: { id: Tab; label: string }[] = [
  { id: "matrix", label: "Performance" },
  { id: "rrg", label: "RRG" },
  { id: "macro", label: "Macro" },
];

export function SectorsPage() {
  const [tab, setTab] = useState<Tab>("matrix");
  const navigate = useNavigate();
  const addKey = useCallback(
    (provider?: string) =>
      void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} }),
    [navigate],
  );

  const perfQuery = useSectorsPerformance();
  const rrgQuery = useSectorsRRG();
  const macroQuery = useMacroDashboard();

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
      <h1 className="text-section font-semibold text-primary">Sector Rotation</h1>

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

      {tab === "matrix" && (
        <>
          {perfQuery.isPending && <SectorMatrixSkeleton />}
          {perfQuery.isError && <ErrorState detail="Could not load sector performance." />}
          {perfQuery.isSuccess && <SectorMatrix rows={perfQuery.data.data} />}
        </>
      )}

      {tab === "rrg" && (
        <>
          {rrgQuery.isPending && <RRGChartSkeleton />}
          {rrgQuery.isError && <ErrorState detail="Could not load RRG data." />}
          {rrgQuery.isSuccess && <RRGChart sectors={rrgQuery.data.data.sectors} />}
        </>
      )}

      {tab === "macro" && (
        <>
          {macroQuery.isPending && <MacroDashboardSkeleton />}
          {macroQuery.isError && <ErrorState detail="Could not load macro data." />}
          {macroQuery.isSuccess && (
            <MacroDashboard
              series={macroQuery.data.data.series}
              missingCapabilities={macroQuery.data.meta?.missing_capabilities ?? []}
              onAddKey={addKey}
            />
          )}
        </>
      )}
    </div>
  );
}
