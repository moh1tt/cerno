// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Portfolio & Risk page (P3-02, PF-1..PF-6).
 * Portfolio selector → Holdings / Performance / Allocation / Risk tabs.
 */
import { useState } from "react";

import { EmptyState, ErrorState, Skeleton, cn } from "@cerno/ui";

import {
  type Portfolio,
  useCreatePortfolio,
  useDeletePortfolio,
  usePortfolios,
} from "../lib/api/use-portfolio";
import { AllocationTab } from "./allocation-tab";
import { HoldingsTab } from "./holdings-tab";
import { PerformanceTab } from "./performance-tab";
import { RiskTab } from "./risk-tab";

type TabId = "holdings" | "performance" | "allocation" | "risk";
const TABS: { id: TabId; label: string }[] = [
  { id: "holdings", label: "Holdings" },
  { id: "performance", label: "Performance" },
  { id: "allocation", label: "Allocation" },
  { id: "risk", label: "Risk & Factors" },
];

// ---------------------------------------------------------------------------
// Create portfolio dialog
// ---------------------------------------------------------------------------

function CreatePortfolioModal({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("");
  const create = useCreatePortfolio();

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    create.mutate({ name: name.trim(), base_currency: "USD" }, { onSuccess: onClose });
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-sm rounded-lg border border-border bg-surface p-6 shadow-lg">
        <h2 className="mb-4 text-section font-semibold text-primary">New portfolio</h2>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1">
            <label htmlFor="pf-name" className="text-sm text-secondary">
              Name
            </label>
            <input
              id="pf-name"
              type="text"
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Main portfolio"
              className="rounded-md border border-border bg-input px-3 py-1.5 text-sm text-primary placeholder:text-secondary focus:outline-none focus:ring-1 focus:ring-brand"
            />
          </div>
          {create.error && <p className="text-sm text-down">{String(create.error)}</p>}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md px-3 py-1.5 text-sm text-secondary hover:text-primary"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!name.trim() || create.isPending}
              className="rounded-md bg-brand px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
            >
              {create.isPending ? "Creating…" : "Create"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Portfolio selector
// ---------------------------------------------------------------------------

function PortfolioSelector({
  portfolios,
  selected,
  onSelect,
  onNew,
}: {
  portfolios: Portfolio[];
  selected: Portfolio | null;
  onSelect: (pf: Portfolio) => void;
  onNew: () => void;
}) {
  const del = useDeletePortfolio();

  return (
    <div className="flex items-center gap-2 flex-wrap">
      <span className="text-sm text-secondary">Portfolio:</span>
      <div className="flex gap-1 flex-wrap">
        {portfolios.map((pf) => (
          <div key={pf.id} className="flex items-center">
            <button
              type="button"
              onClick={() => onSelect(pf)}
              className={cn(
                "rounded-l-md border border-border px-3 py-1 text-sm transition-colors",
                selected?.id === pf.id
                  ? "bg-brand text-white"
                  : "bg-surface text-secondary hover:text-primary",
              )}
            >
              {pf.name}
            </button>
            <button
              type="button"
              aria-label={`Delete ${pf.name}`}
              onClick={() => {
                if (confirm(`Delete portfolio "${pf.name}"?`)) {
                  del.mutate(pf.id);
                }
              }}
              className={cn(
                "-ml-px rounded-r-md border border-border px-2 py-1 text-xs transition-colors",
                selected?.id === pf.id
                  ? "bg-brand/80 text-white hover:bg-brand/60"
                  : "bg-surface text-secondary hover:text-down",
              )}
            >
              ×
            </button>
          </div>
        ))}
      </div>
      <button
        type="button"
        onClick={onNew}
        className="rounded-md border border-border bg-surface px-3 py-1 text-sm text-secondary hover:text-primary"
      >
        + New
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export function PortfolioPage() {
  const { data, isLoading, error } = usePortfolios();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [tab, setTab] = useState<TabId>("holdings");
  const [showCreate, setShowCreate] = useState(false);

  const portfolios = data?.data ?? [];
  const selected = portfolios.find((p) => p.id === selectedId) ?? portfolios[0] ?? null;
  const portfolioId = selected?.id ?? 0;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-6 sm:px-6">
      {/* Header — always visible so the page title is present during load/error */}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-section font-semibold text-primary">Portfolio</h1>
          <p className="text-sm text-secondary">Holdings, performance, allocation and risk.</p>
        </div>
      </div>

      {isLoading ? (
        <Skeleton className="h-64 w-full rounded" />
      ) : error ? (
        <ErrorState detail="Could not load portfolios." />
      ) : (
        <>
          {/* Portfolio selector */}
          <PortfolioSelector
            portfolios={portfolios}
            selected={selected}
            onSelect={(pf) => setSelectedId(pf.id)}
            onNew={() => setShowCreate(true)}
          />

          {showCreate && <CreatePortfolioModal onClose={() => setShowCreate(false)} />}

          {!selected ? (
            <EmptyState
              title="No portfolios"
              description="Create a portfolio to track your holdings and performance."
            />
          ) : (
            <>
              {/* Tab nav */}
              <nav
                role="tablist"
                aria-label="Portfolio sections"
                className="-mx-1 flex overflow-x-auto border-b border-subtle"
              >
                {TABS.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    role="tab"
                    aria-selected={t.id === tab}
                    onClick={() => setTab(t.id)}
                    className={cn(
                      "-mb-px shrink-0 border-b-2 border-transparent px-3 py-2 text-dense whitespace-nowrap text-secondary hover:text-primary",
                      t.id === tab && "border-accent font-medium text-primary",
                    )}
                  >
                    {t.label}
                  </button>
                ))}
              </nav>

              {/* Tab content */}
              <div>
                {tab === "holdings" && <HoldingsTab portfolioId={portfolioId} />}
                {tab === "performance" && <PerformanceTab portfolioId={portfolioId} />}
                {tab === "allocation" && <AllocationTab portfolioId={portfolioId} />}
                {tab === "risk" && <RiskTab portfolioId={portfolioId} />}
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
