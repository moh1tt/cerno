// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Graph Explorer page (P2-07/P3-03, RG-1..RG-9).
 * Entity search → ego graph / table / sankey / exposure / shock / concentration / lead-lag.
 */
import { useState } from "react";

import { EmptyState, ErrorState, Skeleton, cn } from "@cerno/ui";

import {
  type GraphEdge,
  useEgoGraph,
  useEntitySearch,
  useGraphSankey,
  useGraphStats,
  useGraphTable,
} from "../lib/api/use-graph";
import { ConcentrationPanel } from "./concentration-panel";
import { EgoGraphCanvas } from "./ego-graph";
import { EvidencePanel } from "./evidence-panel";
import { ExposureView } from "./exposure-view";
import { GraphTableView } from "./table-view";
import { LeadLagPanel } from "./lead-lag-panel";
import { SankeyView } from "./sankey-view";
import { ShockSimulator } from "./shock-simulator";

type View = "graph" | "table" | "sankey" | "exposure" | "shock" | "concentration" | "lead-lag";
type Direction = "both" | "upstream" | "downstream";

const VIEWS: { id: View; label: string }[] = [
  { id: "graph", label: "Graph" },
  { id: "table", label: "Table" },
  { id: "sankey", label: "Sankey" },
  { id: "exposure", label: "Exposure" },
  { id: "shock", label: "Shock sim" },
  { id: "concentration", label: "Concentration" },
  { id: "lead-lag", label: "Lead-lag" },
];

// ---------------------------------------------------------------------------
// Entity search combobox
// ---------------------------------------------------------------------------

function EntitySearch({
  value,
  onChange,
}: {
  value: string;
  onChange: (ticker: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const { data: results } = useEntitySearch(value);

  function pick(ticker: string) {
    setOpen(false);
    onChange(ticker);
  }

  return (
    <div className="relative w-72">
      <input
        type="search"
        placeholder="Search entity or ticker…"
        value={value}
        onChange={(e) => { setOpen(true); onChange(e.target.value); }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && value.trim()) {
            pick(value.trim().toUpperCase());
          }
        }}
        className="w-full rounded-md border border-border bg-surface px-3 py-1.5 text-sm text-primary placeholder:text-secondary focus:outline-none focus:ring-1 focus:ring-brand"
      />
      {open && results && results.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-56 w-full overflow-y-auto rounded-md border border-border bg-surface shadow-lg">
          {results.map((e) => (
            <li
              key={e.id}
              onMouseDown={() => pick(e.ticker ?? e.id)}
              className="flex cursor-pointer items-center gap-2 px-3 py-2 hover:bg-surface-raised"
            >
              {e.ticker && (
                <span className="font-mono text-xs font-semibold text-brand">
                  {e.ticker}
                </span>
              )}
              <span className="truncate text-sm text-primary">{e.name}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Direction tabs (only shown for graph/table views)
// ---------------------------------------------------------------------------

function DirectionTabs({
  value,
  onChange,
}: {
  value: Direction;
  onChange: (d: Direction) => void;
}) {
  const opts: { id: Direction; label: string }[] = [
    { id: "both", label: "All" },
    { id: "upstream", label: "Suppliers" },
    { id: "downstream", label: "Customers" },
  ];
  return (
    <div className="flex gap-1 rounded-md border border-border bg-surface p-0.5">
      {opts.map((o) => (
        <button
          key={o.id}
          onClick={() => onChange(o.id)}
          className={cn(
            "rounded px-3 py-1 text-xs font-medium transition-colors",
            value === o.id
              ? "bg-surface-raised text-primary"
              : "text-secondary hover:text-primary",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export function GraphPage() {
  const statsQuery = useGraphStats();
  const [ticker, setTicker] = useState("");
  const [direction, setDirection] = useState<Direction>("both");
  const [view, setView] = useState<View>("graph");
  const [edgeSel, setEdgeSel] = useState<{
    ticker: string;
    direction: Direction;
    edge: GraphEdge;
  } | null>(null);
  const selectedEdge =
    edgeSel?.ticker === ticker && edgeSel?.direction === direction ? edgeSel.edge : null;

  const egoQuery = useEgoGraph(ticker, direction);
  const tableQuery = useGraphTable(ticker);
  const sankeyQuery = useGraphSankey(ticker);

  const stats = statsQuery.data;
  const noDataset = !statsQuery.isLoading && stats?.entities === 0;

  if (statsQuery.error) {
    return <ErrorState title="Graph unavailable" detail={String(statsQuery.error)} />;
  }

  if (noDataset) {
    return (
      <EmptyState
        title="Graph dataset not loaded"
        description="Run the 'Ingest Graph' job in the Jobs page to load the relationship dataset."
      />
    );
  }

  const showDirectionTabs = ticker && (view === "graph" || view === "table");

  return (
    <div className="flex h-full flex-col gap-4 p-4">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-3">
        <EntitySearch
          value={ticker}
          onChange={(t) => { setTicker(t); setEdgeSel(null); }}
        />
        {showDirectionTabs && (
          <DirectionTabs value={direction} onChange={setDirection} />
        )}
        {stats && (
          <span className="ml-auto text-xs text-secondary">
            {stats.entities.toLocaleString()} entities · {stats.edges.toLocaleString()} edges
          </span>
        )}
      </div>

      {/* View tabs — only shown when an entity is selected */}
      {ticker && (
        <div className="flex gap-1 overflow-x-auto border-b border-subtle">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              onClick={() => setView(v.id)}
              className={cn(
                "-mb-px shrink-0 border-b-2 border-transparent px-3 py-2 text-dense",
                "whitespace-nowrap text-secondary hover:text-primary",
                view === v.id && "border-brand font-medium text-primary",
              )}
            >
              {v.label}
            </button>
          ))}
        </div>
      )}

      {/* Content */}
      {!ticker ? (
        <EmptyState
          title="Search for an entity"
          description="Enter a ticker symbol or company name above to explore its supply chain."
        />
      ) : (
        <div className="flex min-h-0 flex-1 gap-4">
          {/* Main panel */}
          <div className="flex min-w-0 flex-1 flex-col gap-4">

            {/* Ego graph */}
            {view === "graph" && (
              <>
                {egoQuery.isLoading && <Skeleton className="h-96 w-full rounded-md" />}
                {egoQuery.error && (
                  <ErrorState title="Entity not found" detail={`No entity found for "${ticker}"`} />
                )}
                {egoQuery.data && (
                  <div className="relative h-96 overflow-hidden rounded-md border border-border bg-surface">
                    <EgoGraphCanvas
                      data={egoQuery.data}
                      onEdgeClick={(edge) => setEdgeSel({ ticker, direction, edge })}
                    />
                    <div className="pointer-events-none absolute bottom-2 left-2 text-xs text-secondary">
                      Click an edge to view SEC evidence
                    </div>
                  </div>
                )}
              </>
            )}

            {/* Table view */}
            {view === "table" && (
              <GraphTableView
                rows={tableQuery.data?.rows ?? []}
                loading={tableQuery.isLoading}
                ticker={ticker}
              />
            )}

            {/* Sankey view */}
            {view === "sankey" && (
              <>
                {sankeyQuery.isLoading && <Skeleton className="h-96 w-full rounded-md" />}
                {sankeyQuery.error && <ErrorState detail="Could not load Sankey data." />}
                {sankeyQuery.data && <SankeyView data={sankeyQuery.data.data} />}
              </>
            )}

            {/* Tier-2/3 exposure */}
            {view === "exposure" && <ExposureView ticker={ticker} />}

            {/* Shock simulator */}
            {view === "shock" && <ShockSimulator ticker={ticker} />}

            {/* Concentration risk flags */}
            {view === "concentration" && <ConcentrationPanel ticker={ticker} />}

            {/* Lead-lag monitor */}
            {view === "lead-lag" && <LeadLagPanel ticker={ticker} />}
          </div>

          {/* Evidence panel — right side when edge is selected in graph view */}
          {selectedEdge && view === "graph" && egoQuery.data && (
            <div className="w-80 shrink-0">
              <EvidencePanel
                edge={selectedEdge}
                graph={egoQuery.data}
                onClose={() => setEdgeSel(null)}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
