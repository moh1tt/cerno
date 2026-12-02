// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Screener page (SC-1..SC-6): filter builder, preset library, results grid.
 */
import { useCallback, useEffect, useState } from "react";

import { ErrorState, Skeleton } from "@cerno/ui";

import {
  type FilterChip,
  type Preset,
  useRunScreen,
  useScreenerFields,
  useScreenerPresets,
} from "../lib/api/use-screener";
import { FilterBuilder } from "./filter-builder";
import { PresetPanel } from "./preset-panel";
import { ResultsGrid } from "./results-grid";

const UNIVERSE_OPTIONS = [
  { id: "all", label: "All US" },
  { id: "sp500", label: "S&P 500" },
  { id: "r1000", label: "Russell 1000" },
  { id: "r2000", label: "Russell 2000" },
];

const LIMIT = 500;

export function ScreenerPage() {
  const fieldsQuery = useScreenerFields();
  const presetsQuery = useScreenerPresets();
  const runMutation = useRunScreen();

  const [chips, setChips] = useState<FilterChip[]>([]);
  const [universe, setUniverse] = useState("all");
  const [sortBy, setSortBy] = useState("cerno_score");
  const [sortDesc, setSortDesc] = useState(true);
  const [offset, setOffset] = useState(0);

  const run = useCallback(
    (overrides?: {
      chips?: FilterChip[];
      universe?: string;
      sort_by?: string;
      sort_desc?: boolean;
      offset?: number;
    }) => {
      runMutation.mutate({
        chips: overrides?.chips ?? chips,
        universe: overrides?.universe ?? universe,
        sort_by: overrides?.sort_by ?? sortBy,
        sort_desc: overrides?.sort_desc ?? sortDesc,
        limit: LIMIT,
        offset: overrides?.offset ?? 0,
      });
    },
    [chips, universe, sortBy, sortDesc, runMutation],
  );

  // Auto-run on mount
  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleChipsChange = useCallback(
    (next: FilterChip[]) => {
      setChips(next);
      setOffset(0);
      run({ chips: next });
    },
    [run],
  );

  const handleUniverseChange = useCallback(
    (u: string) => {
      setUniverse(u);
      setOffset(0);
      run({ universe: u });
    },
    [run],
  );

  const handleSort = useCallback(
    (col: string, desc: boolean) => {
      setSortBy(col);
      setSortDesc(desc);
      setOffset(0);
      run({ sort_by: col, sort_desc: desc });
    },
    [run],
  );

  const handlePreset = useCallback(
    (p: Preset) => {
      // Parse preset query into chips
      const parsed: FilterChip[] = p.query.split(/\bAND\b/i).flatMap((part) => {
        const m = /^\s*([a-z_][a-z0-9_]*)\s*(>=|<=|!=|[=<>])\s*(-?[0-9]+(?:\.[0-9]*)?)\s*$/i.exec(
          part,
        );
        if (!m) return [];
        const field = m[1] ?? "";
        const op = m[2] ?? "";
        const val = m[3] ?? "";
        if (!field || !op || !val) return [];
        return [{ field: field.toLowerCase(), op, value: parseFloat(val) }];
      });
      setChips(parsed);
      setOffset(0);
      run({ chips: parsed, universe: p.universe });
    },
    [run],
  );

  const handleLoadMore = useCallback(() => {
    const newOffset = offset + LIMIT;
    setOffset(newOffset);
    run({ offset: newOffset });
  }, [offset, run]);

  const result = runMutation.data?.data;
  const rows = result?.rows ?? [];
  const total = result?.total ?? 0;
  const coverage = result?.coverage;
  const fields = fieldsQuery.data?.data.fields ?? [];

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
      <div className="flex items-center justify-between">
        <h1 className="text-section font-semibold text-primary">Screener</h1>
        {coverage && coverage.total > 0 && (
          <span className="text-micro text-tertiary">
            Coverage: {coverage.with_full_data.toLocaleString()} / {coverage.total.toLocaleString()}{" "}
            securities with full data
          </span>
        )}
      </div>

      {/* Presets */}
      {presetsQuery.isSuccess && presetsQuery.data.data.presets.length > 0 && (
        <PresetPanel presets={presetsQuery.data.data.presets} onSelect={handlePreset} />
      )}

      {/* Controls */}
      <div className="flex flex-col gap-2">
        {/* Row 1: universe + run */}
        <div className="flex items-center gap-3">
          <span className="shrink-0 text-micro text-secondary">Universe</span>
          <select
            value={universe}
            onChange={(e) => handleUniverseChange(e.target.value)}
            className="rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          >
            {UNIVERSE_OPTIONS.map((u) => (
              <option key={u.id} value={u.id}>
                {u.label}
              </option>
            ))}
          </select>
          <div className="flex-1" />
          <button
            onClick={() => run()}
            disabled={runMutation.isPending}
            className="rounded-card border border-brand bg-brand px-4 py-1.5 text-dense font-medium text-on-brand hover:opacity-90 disabled:opacity-50"
          >
            {runMutation.isPending ? "Running…" : "Run"}
          </button>
        </div>
        {/* Row 2: filter builder */}
        {fieldsQuery.isPending ? (
          <Skeleton className="h-9 w-full rounded-card" />
        ) : fieldsQuery.isError ? (
          <span className="text-micro text-down">Could not load fields.</span>
        ) : (
          <FilterBuilder chips={chips} fields={fields} onChipsChange={handleChipsChange} />
        )}
      </div>

      {/* Error */}
      {runMutation.isError && (
        <ErrorState detail="Screener query failed. The screen table may still be building." />
      )}

      {/* Results */}
      {fieldsQuery.isError ? (
        <ErrorState detail="Could not load screener fields." />
      ) : (
        <ResultsGrid
          rows={rows}
          total={total}
          fields={fields}
          isLoading={runMutation.isPending && rows.length === 0}
          sortBy={sortBy}
          sortDesc={sortDesc}
          onSort={handleSort}
          onLoadMore={handleLoadMore}
          hasMore={rows.length < total}
        />
      )}
    </div>
  );
}
