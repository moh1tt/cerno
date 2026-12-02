// SPDX-License-Identifier: AGPL-3.0-or-later
import { useRef, useState } from "react";

import { EmptyState, ErrorState, Skeleton, cn } from "@cerno/ui";

import {
  type GraphEdge,
  type GraphNode,
  useEgoGraph,
  useFullGraph,
  useGraphStats,
  useGraphTable,
} from "../lib/api/use-graph";
import { ConcentrationPanel } from "./concentration-panel";
import { SupplyChainCanvas } from "./supply-chain-canvas";
import { EvidencePanel } from "./evidence-panel";
import { ExposureView } from "./exposure-view";
import { GraphTableView } from "./table-view";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { allWatchlistSymbols, useWatchlistStore } from "../watchlists/store";
import { type JobInfo, upsertJob } from "../lib/api/use-jobs";
import { api } from "../lib/api/client";

const MAX_SEED_TICKERS = 20;

async function collectSeedSymbols(watchlistSymbols: string[]): Promise<string[]> {
  const seen = new Set<string>(watchlistSymbols.map((s) => s.toUpperCase()));
  const seeds = [...seen];

  try {
    const { data: portfolios } = await api.GET("/api/v1/portfolios");
    if (portfolios?.data) {
      for (const p of portfolios.data) {
        if (seeds.length >= MAX_SEED_TICKERS) break;
        const { data: pos } = await api.GET("/api/v1/portfolios/{portfolio_id}/positions", {
          params: { path: { portfolio_id: p.id } },
        });
        for (const row of pos?.data?.positions ?? []) {
          const sym = row.symbol?.toUpperCase();
          if (sym && !seen.has(sym)) {
            seen.add(sym);
            seeds.push(sym);
            if (seeds.length >= MAX_SEED_TICKERS) break;
          }
        }
      }
    }
  } catch {
    // portfolio fetch optional — carry on with watchlist only
  }

  return seeds.slice(0, MAX_SEED_TICKERS);
}

type SubView = "table" | "exposure" | "concentration";
type Direction = "both" | "upstream" | "downstream";

const SUB_VIEWS: { id: SubView; label: string }[] = [
  { id: "table", label: "Table" },
  { id: "exposure", label: "Exposure" },
  { id: "concentration", label: "Concentration" },
];

// ---------------------------------------------------------------------------
// Direction tabs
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
    <div className="flex gap-0.5 rounded-lg border border-border bg-surface p-0.5">
      {opts.map((o) => (
        <button
          key={o.id}
          onClick={() => onChange(o.id)}
          className={cn(
            "rounded-md px-3 py-1 text-xs font-medium transition-colors",
            value === o.id
              ? "bg-elevated text-primary shadow-sm"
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
// Quick stats strip for the selected node
// ---------------------------------------------------------------------------

function NodeStats({
  data,
  centerId,
}: {
  data: NonNullable<ReturnType<typeof useEgoGraph>["data"]>;
  centerId: string;
}) {
  const suppliers = data.edges.filter((e) => e.dst === centerId && e.type === "SUPPLIES").length;
  const customers = data.edges.filter((e) => e.src === centerId && e.type === "SUPPLIES").length;
  const competes = data.edges.filter((e) => e.type === "COMPETES_WITH").length;
  const partners = data.edges.filter((e) => e.type === "PARTNERS_WITH").length;
  const total = data.nodes.length;

  const stats = [
    suppliers > 0 && { label: "Suppliers", count: suppliers, cls: "text-[#4ade80]" },
    customers > 0 && { label: "Customers", count: customers, cls: "text-[#60a5fa]" },
    competes > 0 && { label: "Competes", count: competes, cls: "text-[#f87171]" },
    partners > 0 && { label: "Partners", count: partners, cls: "text-[#38bdf8]" },
    total > 0 && { label: "Total links", count: total, cls: "text-secondary" },
  ].filter(Boolean) as { label: string; count: number; cls: string }[];

  if (!stats.length) return null;

  return (
    <div
      className={cn(
        "grid shrink-0 divide-x divide-subtle border-b border-subtle",
        `grid-cols-${stats.length}`,
      )}
    >
      {stats.map((s) => (
        <div key={s.label} className="flex flex-col items-center gap-0.5 py-3">
          <span className={cn("text-xl font-bold tabular-nums leading-none", s.cls)}>
            {s.count}
          </span>
          <span className="mt-0.5 text-[10px] font-medium uppercase tracking-wide text-tertiary">
            {s.label}
          </span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Node detail panel
// ---------------------------------------------------------------------------

function NodePanel({ node, onClose }: { node: GraphNode; onClose: () => void }) {
  const [view, setView] = useState<SubView>("table");
  const [direction, setDirection] = useState<Direction>("both");

  const ticker = node.ticker ?? "";
  const tableQuery = useGraphTable(ticker);

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Header */}
      <div className="flex shrink-0 items-start justify-between gap-3 px-5 py-4">
        <div className="min-w-0">
          {node.ticker ? (
            <p className="font-mono text-lg font-bold leading-tight text-brand">{node.ticker}</p>
          ) : null}
          <p className="mt-0.5 text-sm text-primary leading-snug">{node.name}</p>
          {node.country && <p className="mt-0.5 text-xs text-tertiary">{node.country}</p>}
        </div>
        <button
          onClick={onClose}
          aria-label="Close"
          className="mt-0.5 shrink-0 rounded-md p-1.5 text-secondary transition-colors hover:bg-surface-raised hover:text-primary"
        >
          ✕
        </button>
      </div>

      {/* Direction + sub-view tabs */}
      <div className="flex shrink-0 flex-col gap-0 border-b border-subtle">
        {view === "table" && (
          <div className="flex items-center gap-3 px-4 py-2">
            <DirectionTabs value={direction} onChange={setDirection} />
          </div>
        )}
        <div className="flex gap-0 overflow-x-auto px-3">
          {SUB_VIEWS.map((v) => (
            <button
              key={v.id}
              onClick={() => setView(v.id)}
              className={cn(
                "-mb-px shrink-0 border-b-2 border-transparent px-3 py-2.5 text-xs font-medium",
                "whitespace-nowrap transition-colors",
                view === v.id ? "border-brand text-primary" : "text-secondary hover:text-primary",
              )}
            >
              {v.label}
            </button>
          ))}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {view === "table" && (
          <GraphTableView
            rows={tableQuery.data?.rows ?? []}
            loading={tableQuery.isLoading}
            ticker={ticker}
          />
        )}
        {view === "exposure" && <ExposureView ticker={ticker} />}
        {view === "concentration" && <ConcentrationPanel ticker={ticker} />}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

const PANEL_MIN = 320;
const PANEL_MAX = 900;
const PANEL_DEFAULT = 384;

function usePanelResize(defaultWidth = PANEL_DEFAULT) {
  const [width, setWidth] = useState(defaultWidth);
  const dragging = useRef(false);
  const startX = useRef(0);
  const startW = useRef(0);

  const onMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    dragging.current = true;
    startX.current = e.clientX;
    startW.current = width;

    const onMove = (ev: MouseEvent) => {
      if (!dragging.current) return;
      const delta = startX.current - ev.clientX;
      setWidth(Math.min(PANEL_MAX, Math.max(PANEL_MIN, startW.current + delta)));
    };
    const onUp = () => {
      dragging.current = false;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  return { width, onMouseDown };
}

export function GraphPage() {
  const statsQuery = useGraphStats();
  const fullGraphQuery = useFullGraph();
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<GraphEdge | null>(null);
  const { width: panelWidth, onMouseDown: onResizeMouseDown } = usePanelResize();

  const qc = useQueryClient();
  const lists = useWatchlistStore((s) => s.lists);
  const composeGraph = useMutation({
    mutationFn: async () => {
      const symbols = await collectSeedSymbols(allWatchlistSymbols(lists));
      const { data, error } = await api.POST("/api/v1/graph/compose", {
        body: { symbols },
        headers: { "Content-Type": "application/json" },
      });
      if (error || !data) throw new Error("Couldn't start compose_graph");
      return data;
    },
    onSuccess: (job) =>
      qc.setQueryData<JobInfo[]>(["jobs"], (old) =>
        old ? upsertJob(old, job as JobInfo) : [job as JobInfo],
      ),
  });

  const stats = statsQuery.data;
  const noDataset = !statsQuery.isLoading && stats?.entities === 0;

  // Top-3 most-connected nodes shown as quick-pick chips in toolbar
  const topNodes = (() => {
    if (!fullGraphQuery.data) return [];
    const deg: Record<string, number> = {};
    for (const e of fullGraphQuery.data.edges) {
      deg[e.src] = (deg[e.src] ?? 0) + 1;
      deg[e.dst] = (deg[e.dst] ?? 0) + 1;
    }
    return [...fullGraphQuery.data.entities]
      .sort((a, b) => (deg[b.id] ?? 0) - (deg[a.id] ?? 0))
      .slice(0, 3);
  })();

  function handleNodeClick(node: GraphNode) {
    setSelectedNode(node);
    setSelectedEdge(null);
  }

  function handleEdgeClick(edge: GraphEdge) {
    setSelectedEdge(edge);
    setSelectedNode(null);
  }

  if (statsQuery.error) {
    return <ErrorState title="Graph unavailable" detail={String(statsQuery.error)} />;
  }

  if (noDataset) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 p-8">
        <EmptyState
          title="Graph not built yet"
          description="Click Build graph to compose the supply-chain graph from your portfolio, watchlist, and screener tickers."
        />
        <button
          onClick={() => composeGraph.mutate()}
          disabled={composeGraph.isPending}
          className="rounded-lg bg-brand px-5 py-2 text-sm font-semibold text-on-brand transition-opacity hover:opacity-90 disabled:opacity-50"
        >
          {composeGraph.isPending ? "Building…" : "Build graph"}
        </button>
      </div>
    );
  }

  const allNodes = fullGraphQuery.data?.entities ?? [];

  return (
    <div className="flex h-full flex-col">
      {/* ── Toolbar ── */}
      <div className="flex shrink-0 items-center gap-4 border-b border-subtle px-5 py-3">
        <div className="flex flex-1 items-center justify-center gap-3">
          <span className="text-sm font-semibold text-primary">Supply Chain Graph</span>
          {stats && (
            <span className="rounded-md border border-subtle bg-surface-raised px-2 py-0.5 text-xs tabular-nums text-secondary">
              {stats.entities} entities · {stats.edges} edges
            </span>
          )}
        </div>

        {/* Quick-pick chips */}
        {topNodes.length > 0 && (
          <div className="flex items-center gap-2 text-xs">
            <span className="text-tertiary">Top hubs:</span>
            {topNodes.map((n) => (
              <button
                key={n.id}
                onClick={() => handleNodeClick(n)}
                className={cn(
                  "rounded-md border px-2 py-0.5 font-mono text-xs font-semibold transition-colors",
                  selectedNode?.id === n.id
                    ? "border-brand bg-brand/10 text-brand"
                    : "border-subtle bg-surface text-secondary hover:border-brand hover:text-primary",
                )}
              >
                {n.ticker ?? n.name}
              </button>
            ))}
          </div>
        )}

        <div className="ml-auto flex items-center gap-3">
          {!selectedNode && !selectedEdge && (
            <span className="text-xs text-tertiary">Click a node to explore · scroll to zoom</span>
          )}
          <button
            onClick={() => composeGraph.mutate()}
            disabled={composeGraph.isPending}
            className={cn(
              "flex items-center gap-1.5 rounded-lg border border-subtle px-3 py-1.5 text-xs font-medium transition-colors",
              composeGraph.isPending
                ? "cursor-not-allowed text-tertiary"
                : "text-secondary hover:border-brand hover:text-primary",
            )}
          >
            {composeGraph.isPending ? "Building…" : "Build graph"}
          </button>
        </div>
      </div>

      {/* ── Canvas + panels ── */}
      <div className="flex min-h-0 flex-1">
        {/* Full graph canvas — always fills remaining space */}
        <div className="relative min-h-0 flex-1">
          {fullGraphQuery.isLoading && (
            <div className="absolute inset-0 flex items-center justify-center bg-canvas">
              <Skeleton className="h-64 w-96 rounded-xl" />
            </div>
          )}
          {fullGraphQuery.error && (
            <div className="p-6">
              <ErrorState title="Graph failed to load" detail={String(fullGraphQuery.error)} />
            </div>
          )}
          {fullGraphQuery.data && (
            <SupplyChainCanvas
              data={fullGraphQuery.data}
              selectedNodeId={selectedNode?.id ?? null}
              onNodeClick={handleNodeClick}
              onEdgeClick={handleEdgeClick}
            />
          )}
        </div>

        {/* Node detail panel */}
        {selectedNode && (
          <div
            className="relative flex shrink-0 overflow-hidden border-l border-subtle bg-surface"
            style={{ width: panelWidth }}
          >
            {/* drag handle */}
            <div
              onMouseDown={onResizeMouseDown}
              className="absolute left-0 top-0 h-full w-1 cursor-col-resize hover:bg-brand/40 active:bg-brand/60 transition-colors z-10"
            />
            <div className="flex-1 overflow-y-auto">
              <NodePanel
                node={selectedNode}
                onClose={() => {
                  setSelectedNode(null);
                  setSelectedEdge(null);
                }}
              />
            </div>
          </div>
        )}

        {/* Edge evidence panel (when edge clicked without a node selected) */}
        {selectedEdge && !selectedNode && (
          <div
            className="relative flex shrink-0 overflow-hidden border-l border-subtle bg-surface"
            style={{ width: panelWidth }}
          >
            <div
              onMouseDown={onResizeMouseDown}
              className="absolute left-0 top-0 h-full w-1 cursor-col-resize hover:bg-brand/40 active:bg-brand/60 transition-colors z-10"
            />
            <div className="flex-1 overflow-y-auto">
              <EvidencePanel
                edge={selectedEdge}
                nodes={allNodes}
                onClose={() => setSelectedEdge(null)}
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
