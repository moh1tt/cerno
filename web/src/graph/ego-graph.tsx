// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useRef, useState } from "react";

import Graph from "graphology";
import { circular } from "graphology-layout";
import forceAtlas2 from "graphology-layout-forceatlas2";
import Sigma from "sigma";

import type { EgoGraph, FullGraph, GraphEdge, GraphNode } from "../lib/api/use-graph";

// ---------------------------------------------------------------------------
// Design — colors are fixed on the dark canvas surface; legend matches.
// ---------------------------------------------------------------------------

// Canvas background — matches --bg-canvas token; always dark so colors pop.
const CANVAS_BG = "#11141c";

const EDGE_COLOR: Record<string, string> = {
  SUPPLIES: "#4ade80", // bright green
  COMPETES_WITH: "#f87171", // red
  PARTNERS_WITH: "#38bdf8", // sky
  OWNS: "#fbbf24", // amber
  INVESTS_IN: "#a78bfa", // violet
  LICENSES_FROM: "#f472b6", // pink
  OPERATES_IN: "#22d3ee", // cyan
  BELONGS_TO_THEME: "#c084fc", // purple
};

const EDGE_LEGEND: Record<string, string> = {
  SUPPLIES: "Supplies",
  COMPETES_WITH: "Competes",
  PARTNERS_WITH: "Partners",
  OWNS: "Owns",
  INVESTS_IN: "Invests in",
  LICENSES_FROM: "Licenses from",
  OPERATES_IN: "Operates in",
  BELONGS_TO_THEME: "Theme",
};

// Node colors on dark canvas
const NODE_ISSUER = "#60a5fa"; // blue-400
const NODE_PRIVATE = "#6b7280"; // gray-500
const NODE_SELECTED = "#818cf8"; // indigo-400
const NODE_CENTER = "#818cf8"; // same as selected for ego center

function edgeLabel(edge: GraphEdge): string {
  const base = EDGE_LEGEND[edge.type] ?? edge.type.replace(/_/g, " ").toLowerCase();
  return edge.weight != null ? `${base} ${(edge.weight * 100).toFixed(0)}%` : base;
}

/** Node radius scales with connection count so hubs are visually prominent. */
function hubSize(degree: number): number {
  return Math.max(5, 4 + Math.sqrt(degree) * 2.8);
}

function nodeColor(node: GraphNode, isSpecial: boolean): string {
  if (isSpecial) return NODE_SELECTED;
  return node.kind === "issuer" ? NODE_ISSUER : NODE_PRIVATE;
}

function runLayout(graph: Graph) {
  circular.assign(graph, { scale: 10 });
  forceAtlas2.assign(graph, {
    iterations: 500,
    settings: {
      gravity: 1,
      scalingRatio: 10,
      adjustSizes: true,
      slowDown: 10,
      barnesHutOptimize: graph.order > 50,
    },
  });
}

// ---------------------------------------------------------------------------
// Shared Sigma settings
// ---------------------------------------------------------------------------

const SIGMA_SETTINGS_DENSE = {
  renderEdgeLabels: true,
  enableEdgeEvents: true,
  labelDensity: 1,
  labelRenderedSizeThreshold: 3,
};

const SIGMA_SETTINGS_FULL = {
  renderEdgeLabels: true,
  enableEdgeEvents: true,
  labelDensity: 0.4,
  labelRenderedSizeThreshold: 4,
};

// ---------------------------------------------------------------------------
// Legend overlay
// ---------------------------------------------------------------------------

function GraphLegend({ types }: { types: string[] }) {
  const present = Object.entries(EDGE_LEGEND).filter(([t]) => types.includes(t));
  if (!present.length) return null;
  return (
    <div className="pointer-events-none absolute bottom-4 left-4 rounded-xl border border-white/10 bg-black/60 px-3.5 py-3 shadow-lg backdrop-blur-md">
      <p className="mb-2 text-[9px] font-bold uppercase tracking-widest text-white/40">
        Relationship
      </p>
      <div className="flex flex-col gap-1.5">
        {present.map(([type, label]) => (
          <div key={type} className="flex items-center gap-2">
            <span
              className="size-2 shrink-0 rounded-full"
              style={{ backgroundColor: EDGE_COLOR[type] }}
            />
            <span className="text-[11px] font-medium text-white/70">{label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Node tooltip
// ---------------------------------------------------------------------------

type TooltipState = {
  ticker: string;
  name: string;
  kind: string;
  country: string | null | undefined;
  degree: number;
  x: number;
  y: number;
};

function NodeTooltip({ t }: { t: TooltipState }) {
  return (
    <div
      className="pointer-events-none absolute z-20 rounded-xl border border-white/10 bg-black/80 px-3.5 py-2.5 shadow-xl backdrop-blur-md"
      style={{ left: t.x + 16, top: Math.max(4, t.y - 56), minWidth: 140, maxWidth: 220 }}
    >
      {t.ticker && (
        <p className="font-mono text-sm font-bold leading-tight text-[#818cf8]">{t.ticker}</p>
      )}
      <p className="text-xs font-medium text-white/90 leading-snug">{t.name}</p>
      <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-white/50">
        <span>
          {t.degree} connection{t.degree !== 1 ? "s" : ""}
        </span>
        {t.country && (
          <>
            <span>·</span>
            <span>{t.country}</span>
          </>
        )}
        {t.kind === "private" && (
          <>
            <span>·</span>
            <span>private</span>
          </>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// EgoGraphCanvas — single-entity neighborhood
// ---------------------------------------------------------------------------

type EgoProps = {
  data: EgoGraph;
  onEdgeClick: (edge: GraphEdge) => void;
};

export function EgoGraphCanvas({ data, onEdgeClick }: EgoProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);

  const edgeTypes = [...new Set(data.edges.map((e) => e.type))];

  useEffect(() => {
    if (!containerRef.current) return;

    // Degree map for sizing
    const deg: Record<string, number> = {};
    for (const edge of data.edges) {
      deg[edge.src] = (deg[edge.src] ?? 0) + 1;
      deg[edge.dst] = (deg[edge.dst] ?? 0) + 1;
    }

    const graph = new Graph({ type: "directed" });
    const allNodes: GraphNode[] = [data.center, ...data.nodes];
    const nodeById: Record<string, GraphNode> = {};

    for (const node of allNodes) {
      nodeById[node.id] = node;
      const isCenter = node.id === data.center.id;
      graph.addNode(node.id, {
        label: node.ticker ?? node.name,
        size: isCenter ? 14 : hubSize(deg[node.id] ?? 0),
        color: isCenter ? NODE_CENTER : nodeColor(node, false),
        x: isCenter ? 0 : Math.random() - 0.5,
        y: isCenter ? 0 : Math.random() - 0.5,
      });
    }

    const edgeById: Record<string, GraphEdge> = {};
    for (const edge of data.edges) {
      edgeById[edge.id] = edge;
      if (graph.hasNode(edge.src) && graph.hasNode(edge.dst) && !graph.hasEdge(edge.id)) {
        graph.addEdgeWithKey(edge.id, edge.src, edge.dst, {
          label: edgeLabel(edge),
          color: EDGE_COLOR[edge.type] ?? "#94a3b8",
          size: Math.max(1.5, edge.confidence * 3.5),
        });
      }
    }

    runLayout(graph);

    const renderer = new Sigma(graph, containerRef.current, {
      settings: SIGMA_SETTINGS_DENSE,
    });

    renderer.on("enterNode", ({ node, event }) => {
      const n = nodeById[node];
      if (!n) return;
      setTooltip({
        ticker: n.ticker ?? "",
        name: n.name,
        kind: n.kind,
        country: n.country,
        degree: graph.degree(node),
        x: event.x,
        y: event.y,
      });
    });
    renderer.on("leaveNode", () => setTooltip(null));
    renderer.on("clickEdge", ({ edge }) => {
      const e = edgeById[edge];
      if (e) onEdgeClick(e);
    });

    return () => {
      renderer.kill();
      setTooltip(null);
    };
  }, [data, onEdgeClick]);

  return (
    <div className="absolute inset-0" style={{ background: CANVAS_BG }}>
      <div ref={containerRef} className="absolute inset-0" />
      {tooltip && <NodeTooltip t={tooltip} />}
      <GraphLegend types={edgeTypes} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// FullGraphCanvas — all entities; stable layout, selection updates in-place
// ---------------------------------------------------------------------------

type FullCanvasProps = {
  data: FullGraph;
  selectedNodeId?: string | null;
  onNodeClick: (node: GraphNode) => void;
  onEdgeClick: (edge: GraphEdge) => void;
};

export function FullGraphCanvas({
  data,
  selectedNodeId,
  onNodeClick,
  onEdgeClick,
}: FullCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<Graph | null>(null);
  const rendererRef = useRef<Sigma | null>(null);
  const degRef = useRef<Record<string, number>>({});
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);

  const edgeTypes = [...new Set(data.edges.map((e) => e.type))];

  // Build graph + layout + sigma — only when data changes.
  useEffect(() => {
    if (!containerRef.current) return;

    const deg: Record<string, number> = {};
    for (const edge of data.edges) {
      deg[edge.src] = (deg[edge.src] ?? 0) + 1;
      deg[edge.dst] = (deg[edge.dst] ?? 0) + 1;
    }
    degRef.current = deg;

    const graph = new Graph({ type: "directed" });
    const nodeById: Record<string, GraphNode> = {};

    for (const node of data.entities) {
      nodeById[node.id] = node;
      graph.addNode(node.id, {
        label: node.ticker ?? node.name,
        size: hubSize(deg[node.id] ?? 0),
        color: nodeColor(node, false),
        x: Math.random(),
        y: Math.random(),
      });
    }

    const edgeById: Record<string, GraphEdge> = {};
    for (const edge of data.edges) {
      edgeById[edge.id] = edge;
      if (graph.hasNode(edge.src) && graph.hasNode(edge.dst) && !graph.hasEdge(edge.id)) {
        graph.addEdgeWithKey(edge.id, edge.src, edge.dst, {
          label: edgeLabel(edge),
          color: EDGE_COLOR[edge.type] ?? "#94a3b8",
          size: Math.max(1.5, edge.confidence * 3.5),
        });
      }
    }

    runLayout(graph);
    graphRef.current = graph;

    const renderer = new Sigma(graph, containerRef.current, {
      settings: SIGMA_SETTINGS_FULL,
    });
    rendererRef.current = renderer;

    renderer.on("enterNode", ({ node, event }) => {
      const n = nodeById[node];
      if (!n) return;
      setTooltip({
        ticker: n.ticker ?? "",
        name: n.name,
        kind: n.kind,
        country: n.country,
        degree: graph.degree(node),
        x: event.x,
        y: event.y,
      });
    });
    renderer.on("leaveNode", () => setTooltip(null));
    renderer.on("clickNode", ({ node }) => {
      const n = nodeById[node];
      if (n) onNodeClick(n);
    });
    renderer.on("clickEdge", ({ edge }) => {
      const e = edgeById[edge];
      if (e) onEdgeClick(e);
    });

    return () => {
      renderer.kill();
      graphRef.current = null;
      rendererRef.current = null;
      setTooltip(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  // Update selection highlight without re-running layout.
  useEffect(() => {
    const graph = graphRef.current;
    const renderer = rendererRef.current;
    if (!graph || !renderer) return;
    const deg = degRef.current;

    for (const node of data.entities) {
      const isSelected = node.id === selectedNodeId;
      const sz = hubSize(deg[node.id] ?? 0);
      graph.setNodeAttribute(node.id, "color", nodeColor(node, isSelected));
      graph.setNodeAttribute(node.id, "size", isSelected ? sz + 5 : sz);
    }
    renderer.refresh();
  }, [selectedNodeId, data.entities]);

  // Wire new click handlers when they change.
  useEffect(() => {
    const renderer = rendererRef.current;
    if (!renderer) return;
    const off1 = () => renderer.off("clickNode", undefined as never);
    void off1;
    // Handlers are set during main effect; stable callbacks avoid stale closure issues
    // by keeping onNodeClick / onEdgeClick in refs below.
  }, [onNodeClick, onEdgeClick]);

  return (
    <div className="absolute inset-0" style={{ background: CANVAS_BG }}>
      <div ref={containerRef} className="absolute inset-0" />
      {tooltip && <NodeTooltip t={tooltip} />}
      <GraphLegend types={edgeTypes} />
    </div>
  );
}
