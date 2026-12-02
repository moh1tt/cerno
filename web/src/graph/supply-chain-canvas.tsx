// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Supply-chain canvas: card nodes arranged in supply-chain tiers (left → right),
 * connected by bezier-path edges with relationship labels.
 * Uses SVG for edges + HTML foreignObject for rich card nodes with live prices.
 */
import { useRef, useState } from "react";

import { useQuoteBatch, useQuoteStore } from "../lib/live/quotes";
import type { FullGraph, GraphEdge, GraphNode } from "../lib/api/use-graph";

// ---------------------------------------------------------------------------
// Layout constants
// ---------------------------------------------------------------------------

const NODE_W = 120;
const NODE_H = 72;
const TIER_COL = 190; // px per tier column
const NODE_ROW = 96; // px per row within a tier
const PAD_X = 40;
const PAD_Y = 40;

// ---------------------------------------------------------------------------
// Colors — fixed palette on dark canvas
// ---------------------------------------------------------------------------

const CANVAS_BG = "#0d1117";
const CARD_BG = "#161b22";
const CARD_SEL = "#1a1f3a";
const BORDER_DEF = "#30363d";
const BORDER_SEL = "#818cf8";

const EDGE_COLOR: Record<string, string> = {
  SUPPLIES: "#3fb950",
  COMPETES_WITH: "#f85149",
  PARTNERS_WITH: "#58a6ff",
  OWNS: "#e3b341",
  INVESTS_IN: "#bc8cff",
  LICENSES_FROM: "#ff7b72",
  OPERATES_IN: "#39d353",
  BELONGS_TO_THEME: "#c084fc",
};

const EDGE_DASH: Record<string, string | undefined> = {
  COMPETES_WITH: "6 3",
  LICENSES_FROM: "4 4",
};

const EDGE_LABEL: Record<string, string> = {
  SUPPLIES: "Supplies",
  COMPETES_WITH: "Competes",
  PARTNERS_WITH: "Partners",
  OWNS: "Owns",
  INVESTS_IN: "Invests in",
  LICENSES_FROM: "Licenses from",
  OPERATES_IN: "Operates in",
  BELONGS_TO_THEME: "Theme",
};

// ---------------------------------------------------------------------------
// Tier computation (longest-path from sources over SUPPLIES edges)
// ---------------------------------------------------------------------------

function computeTiers(entities: GraphNode[], edges: GraphEdge[]): Map<string, number> {
  const supply = edges.filter((e) => e.type === "SUPPLIES");
  const inDeg = new Map<string, number>(entities.map((n) => [n.id, 0]));
  const outEdges = new Map<string, string[]>(entities.map((n) => [n.id, []]));

  for (const e of supply) {
    inDeg.set(e.dst, (inDeg.get(e.dst) ?? 0) + 1);
    outEdges.get(e.src)?.push(e.dst);
  }

  const tier = new Map<string, number>();
  const queue: string[] = [];

  for (const [id, deg] of inDeg) {
    if (deg === 0) {
      tier.set(id, 0);
      queue.push(id);
    }
  }

  while (queue.length) {
    const id = queue.shift() as string;
    const t = tier.get(id) ?? 0;
    for (const dst of outEdges.get(id) ?? []) {
      const next = t + 1;
      const cur = tier.get(dst);
      if (cur == null || cur < next) {
        tier.set(dst, next);
        queue.push(dst);
      }
    }
  }

  // Nodes disconnected from SUPPLIES get tier 0
  for (const n of entities) if (!tier.has(n.id)) tier.set(n.id, 0);
  return tier;
}

// ---------------------------------------------------------------------------
// Position computation
// ---------------------------------------------------------------------------

type Pos = { x: number; y: number };

function computePositions(entities: GraphNode[], tiers: Map<string, number>): Map<string, Pos> {
  const byTier = new Map<number, string[]>();
  for (const [id, t] of tiers) {
    const arr = byTier.get(t) ?? [];
    arr.push(id);
    byTier.set(t, arr);
  }

  const maxInTier = Math.max(...[...byTier.values()].map((a) => a.length));
  const canvasH = PAD_Y * 2 + maxInTier * NODE_ROW;

  const positions = new Map<string, Pos>();
  for (const [t, ids] of byTier) {
    const x = PAD_X + t * TIER_COL;
    const totalH = ids.length * NODE_ROW - (NODE_ROW - NODE_H);
    const startY = (canvasH - totalH) / 2;
    ids.forEach((id, i) => {
      positions.set(id, { x, y: startY + i * NODE_ROW });
    });
  }
  return positions;
}

// ---------------------------------------------------------------------------
// Edge path helpers
// ---------------------------------------------------------------------------

function supplyPath(sx: number, sy: number, tx: number, ty: number): string {
  const tension = Math.max(60, Math.abs(tx - sx) * 0.45);
  return `M ${sx} ${sy} C ${sx + tension} ${sy}, ${tx - tension} ${ty}, ${tx} ${ty}`;
}

function sameTierPath(sx: number, sy: number, tx: number, ty: number, up: boolean): string {
  const mx = (sx + tx) / 2;
  const arc = up ? -55 : 55;
  return `M ${sx} ${sy} Q ${mx} ${(sy + ty) / 2 + arc}, ${tx} ${ty}`;
}

// Midpoint along a cubic bezier at t=0.5
function bezierMid(sx: number, sy: number, tx: number, ty: number): Pos {
  const tension = Math.max(60, Math.abs(tx - sx) * 0.45);
  const t = 0.5;
  const mt = 1 - t;
  const p1x = sx,
    p1y = sy;
  const p2x = sx + tension,
    p2y = sy;
  const p3x = tx - tension,
    p3y = ty;
  const p4x = tx,
    p4y = ty;
  return {
    x: mt ** 3 * p1x + 3 * mt ** 2 * t * p2x + 3 * mt * t ** 2 * p3x + t ** 3 * p4x,
    y: mt ** 3 * p1y + 3 * mt ** 2 * t * p2y + 3 * mt * t ** 2 * p3y + t ** 3 * p4y,
  };
}

// ---------------------------------------------------------------------------
// Node card (SVG foreignObject → HTML)
// ---------------------------------------------------------------------------

type CardProps = {
  node: GraphNode;
  x: number;
  y: number;
  selected: boolean;
  last?: number | undefined;
  change_pct?: number | null | undefined;
  onClick: () => void;
};

function NodeCard({ node, x, y, selected, last, change_pct, onClick }: CardProps) {
  const ticker = node.ticker ?? node.name.slice(0, 5).toUpperCase();
  const price =
    last != null
      ? last.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      : null;
  const pct = change_pct != null ? (change_pct * 100).toFixed(2) : null;
  const up = change_pct != null ? change_pct >= 0 : null;

  return (
    <g onClick={onClick} style={{ cursor: "pointer" }}>
      {/* Glow on selection */}
      {selected && (
        <rect
          x={x - 3}
          y={y - 3}
          width={NODE_W + 6}
          height={NODE_H + 6}
          rx={11}
          fill="none"
          stroke="#818cf8"
          strokeWidth={2}
          opacity={0.35}
        />
      )}
      <rect
        x={x}
        y={y}
        width={NODE_W}
        height={NODE_H}
        rx={8}
        fill={selected ? CARD_SEL : CARD_BG}
        stroke={selected ? BORDER_SEL : BORDER_DEF}
        strokeWidth={selected ? 1.5 : 1}
      />

      {/* Ticker */}
      <text
        x={x + 10}
        y={y + 22}
        fontFamily="'JetBrains Mono', 'Fira Mono', ui-monospace, monospace"
        fontWeight="700"
        fontSize="15"
        fill={selected ? "#a5b4fc" : "#818cf8"}
      >
        {ticker}
      </text>

      {/* Kind dot */}
      <circle
        cx={x + NODE_W - 10}
        cy={y + 14}
        r={4}
        fill={node.kind === "issuer" ? "#3fb950" : "#6b7280"}
        opacity={0.8}
      />

      {/* Price */}
      <text
        x={x + 10}
        y={y + 41}
        fontFamily="ui-monospace, monospace"
        fontWeight="600"
        fontSize="12"
        fill="#c9d1d9"
      >
        {price ? `$${price}` : node.name.length > 14 ? node.name.slice(0, 14) + "…" : node.name}
      </text>

      {/* Change */}
      {pct != null && (
        <text
          x={x + 10}
          y={y + 58}
          fontFamily="ui-monospace, monospace"
          fontWeight="500"
          fontSize="11"
          fill={up ? "#3fb950" : "#f85149"}
        >
          {up ? "▲" : "▼"} {up ? "+" : ""}
          {pct}%
        </text>
      )}

      {/* Private label */}
      {!pct && node.kind !== "issuer" && (
        <text x={x + 10} y={y + 58} fontSize="10" fill="#6b7280" fontFamily="system-ui">
          private · {node.country ?? ""}
        </text>
      )}

      {/* Country for public without price yet */}
      {!pct && node.kind === "issuer" && node.country && (
        <text x={x + 10} y={y + 58} fontSize="10" fill="#484f58" fontFamily="system-ui">
          {node.country}
        </text>
      )}
    </g>
  );
}

// ---------------------------------------------------------------------------
// Edge renderer
// ---------------------------------------------------------------------------

type EdgeProps = {
  edge: GraphEdge;
  srcPos: Pos;
  dstPos: Pos;
  srcTier: number;
  dstTier: number;
  idx: number; // for arc direction alternation on same-tier edges
  onClick: () => void;
};

function EdgeLine({ edge, srcPos, dstPos, srcTier, dstTier, idx, onClick }: EdgeProps) {
  const color = EDGE_COLOR[edge.type] ?? "#6b7280";
  const dash = EDGE_DASH[edge.type];

  // Source exits right edge, target enters left edge
  const sx = srcPos.x + NODE_W;
  const sy = srcPos.y + NODE_H / 2;
  const tx = dstPos.x;
  const ty = dstPos.y + NODE_H / 2;

  const sameTier = srcTier === dstTier;
  const d = sameTier ? sameTierPath(sx, sy, tx, ty, idx % 2 === 0) : supplyPath(sx, sy, tx, ty);

  const mid = sameTier
    ? { x: (sx + tx) / 2, y: (sy + ty) / 2 + (idx % 2 === 0 ? -50 : 50) }
    : bezierMid(sx, sy, tx, ty);

  const label =
    edge.weight != null
      ? `${(edge.weight * 100).toFixed(0)}%`
      : (EDGE_LABEL[edge.type] ?? edge.type.replace(/_/g, " "));

  return (
    <g onClick={onClick} style={{ cursor: "pointer" }}>
      {/* Hit area */}
      <path d={d} stroke="transparent" strokeWidth={12} fill="none" />
      {/* Visible edge */}
      <path
        d={d}
        stroke={color}
        strokeWidth={1.8}
        fill="none"
        strokeDasharray={dash}
        opacity={0.75}
        markerEnd={`url(#arrow-${edge.type})`}
      />
      {/* Label */}
      <g transform={`translate(${mid.x}, ${mid.y})`}>
        <rect x={-18} y={-9} width={36} height={16} rx={4} fill="#0d1117" opacity={0.85} />
        <text
          x={0}
          y={3}
          textAnchor="middle"
          fontFamily="system-ui"
          fontSize="9"
          fill={color}
          fontWeight="600"
        >
          {label}
        </text>
      </g>
    </g>
  );
}

// ---------------------------------------------------------------------------
// Legend
// ---------------------------------------------------------------------------

function Legend({ types }: { types: string[] }) {
  const present = Object.entries(EDGE_LABEL).filter(([t]) => types.includes(t));
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-5 py-2.5 text-[11px]">
      {present.map(([type, label]) => (
        <div key={type} className="flex items-center gap-1.5">
          <svg width="22" height="6" viewBox="0 0 22 6">
            <line
              x1="0"
              y1="3"
              x2="22"
              y2="3"
              stroke={EDGE_COLOR[type]}
              strokeWidth="2"
              strokeDasharray={EDGE_DASH[type]}
            />
          </svg>
          <span style={{ color: "#6b7280" }}>{label}</span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main canvas component
// ---------------------------------------------------------------------------

type Props = {
  data: FullGraph;
  selectedNodeId: string | null | undefined;
  onNodeClick: (node: GraphNode) => void;
  onEdgeClick: (edge: GraphEdge) => void;
};

export function SupplyChainCanvas({ data, selectedNodeId, onNodeClick, onEdgeClick }: Props) {
  const containerRef = useRef<SVGSVGElement>(null);
  const [transform, setTransform] = useState({ x: 24, y: 0, scale: 1 });
  const [isDragging, setIsDragging] = useState(false);
  const dragRef = useRef({ dragging: false, startX: 0, startY: 0, tx: 0, ty: 0 });

  // Seed quotes for all tickers
  const tickers = data.entities.map((n) => n.ticker).filter((t): t is string => t != null);
  useQuoteBatch(tickers);
  const quotes = useQuoteStore((s) => s.quotes);

  // Compute layout
  const tiers = computeTiers(data.entities, data.edges);
  const positions = computePositions(data.entities, tiers);

  const edgeTypes = [...new Set(data.edges.map((e) => e.type))];

  // Pan/zoom
  function onMouseDown(e: React.MouseEvent<SVGSVGElement>) {
    dragRef.current = {
      dragging: true,
      startX: e.clientX,
      startY: e.clientY,
      tx: transform.x,
      ty: transform.y,
    };
    setIsDragging(true);
  }
  function onMouseMove(e: React.MouseEvent<SVGSVGElement>) {
    if (!dragRef.current.dragging) return;
    setTransform((t) => ({
      ...t,
      x: dragRef.current.tx + e.clientX - dragRef.current.startX,
      y: dragRef.current.ty + e.clientY - dragRef.current.startY,
    }));
  }
  function onMouseUp() {
    dragRef.current.dragging = false;
    setIsDragging(false);
  }
  function onWheel(e: React.WheelEvent<SVGSVGElement>) {
    e.preventDefault();
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const factor = e.deltaY < 0 ? 1.12 : 0.9;
    setTransform((t) => {
      const ns = Math.min(3, Math.max(0.25, t.scale * factor));
      return {
        x: mx - (mx - t.x) * (ns / t.scale),
        y: my - (my - t.y) * (ns / t.scale),
        scale: ns,
      };
    });
  }

  const sameTierEdgeCounts: Record<string, number> = {};

  return (
    <div className="flex h-full flex-col" style={{ background: CANVAS_BG }}>
      <svg
        ref={containerRef}
        className="min-h-0 flex-1 select-none"
        style={{ cursor: isDragging ? "grabbing" : "grab", display: "block" }}
        onMouseDown={onMouseDown}
        onMouseMove={onMouseMove}
        onMouseUp={onMouseUp}
        onMouseLeave={onMouseUp}
        onWheel={onWheel}
      >
        {/* Arrow markers per edge type */}
        <defs>
          {Object.entries(EDGE_COLOR).map(([type, color]) => (
            <marker
              key={type}
              id={`arrow-${type}`}
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="5"
              markerHeight="5"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill={color} opacity={0.75} />
            </marker>
          ))}
        </defs>

        <g transform={`translate(${transform.x}, ${transform.y}) scale(${transform.scale})`}>
          {/* Tier column headers — generic positional labels (industry-agnostic) */}
          {(() => {
            const tierNums = [...new Set(tiers.values())].sort((a, b) => a - b);
            const maxT = tierNums[tierNums.length - 1] ?? 0;
            function tierLabel(t: number): string {
              if (t === 0 && maxT === 0) return "All";
              if (t === 0) return "Upstream";
              if (t === maxT) return "Downstream";
              return `Mid · T${t}`;
            }
            return tierNums.map((t) => {
              const lbl = tierLabel(t);
              const x = PAD_X + t * TIER_COL;
              return (
                <g key={t}>
                  <rect
                    x={x}
                    y={8}
                    width={NODE_W}
                    height={22}
                    rx={4}
                    fill="#161b22"
                    stroke="#30363d"
                    strokeWidth={1}
                  />
                  <text
                    x={x + NODE_W / 2}
                    y={23}
                    textAnchor="middle"
                    fontFamily="system-ui"
                    fontSize="9"
                    fontWeight="700"
                    fill="#484f58"
                    letterSpacing="0.06em"
                  >
                    {lbl.toUpperCase()}
                  </text>
                </g>
              );
            });
          })()}

          {/* Edges — render before nodes so nodes appear on top */}
          {data.edges.map((edge) => {
            const src = positions.get(edge.src);
            const dst = positions.get(edge.dst);
            if (!src || !dst) return null;
            const st = tiers.get(edge.src) ?? 0;
            const dt = tiers.get(edge.dst) ?? 0;
            const key = `${edge.src}-${edge.dst}`;
            const idx = sameTierEdgeCounts[key] ?? 0;
            if (st === dt) sameTierEdgeCounts[key] = idx + 1;
            return (
              <EdgeLine
                key={edge.id}
                edge={edge}
                srcPos={src}
                dstPos={dst}
                srcTier={st}
                dstTier={dt}
                idx={idx}
                onClick={() => onEdgeClick(edge)}
              />
            );
          })}

          {/* Nodes */}
          {data.entities.map((node) => {
            const pos = positions.get(node.id);
            if (!pos) return null;
            const q = node.ticker ? quotes[node.ticker] : undefined;
            return (
              <NodeCard
                key={node.id}
                node={node}
                x={pos.x}
                y={pos.y}
                selected={node.id === selectedNodeId}
                last={q?.last}
                change_pct={q?.change_pct}
                onClick={() => onNodeClick(node)}
              />
            );
          })}
        </g>
      </svg>

      {/* Bottom legend */}
      <div className="shrink-0 border-t border-white/5" style={{ background: "#0d1117" }}>
        <Legend types={edgeTypes} />
      </div>
    </div>
  );
}
