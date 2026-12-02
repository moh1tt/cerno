// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Market heatmap treemap (SM-2). CSS-based squarified layout; ECharts canvas can replace
 * this when added to the dependency tree for 500-tile 30fps performance.
 */
import { useRef, useState, useMemo } from "react";

import { cn } from "@cerno/ui";

import { type HeatmapTile } from "../lib/api/use-markets";

// ---- Types ------------------------------------------------------------------

type Period = "1d" | "1w" | "1m" | "3m" | "ytd" | "1y";
const PERIODS: { id: Period; label: string }[] = [
  { id: "1d", label: "1D" },
  { id: "1w", label: "1W" },
  { id: "1m", label: "1M" },
  { id: "3m", label: "3M" },
  { id: "ytd", label: "YTD" },
  { id: "1y", label: "1Y" },
];

// ---- Squarified layout (simplified rows) ------------------------------------

interface TileRect {
  tile: HeatmapTile;
  x: number;
  y: number;
  w: number;
  h: number;
}

function squarify(tiles: HeatmapTile[], W: number, H: number): TileRect[] {
  if (!tiles.length || W <= 0 || H <= 0) return [];
  const total = tiles.reduce((s, t) => s + (t.mkt_cap ?? 1), 0);
  const rects: TileRect[] = [];

  let remaining = [...tiles];
  let x = 0;
  let y = 0;
  let w = W;
  let h = H;

  while (remaining.length > 0 && w > 1 && h > 1) {
    const isHorizontal = w >= h;
    const dim = isHorizontal ? w : h; // length along which tiles are laid out
    const areaLeft = w * h;

    // Greedy row: keep adding tiles while the worst aspect ratio improves.
    // All areas are normalised to pixel-area (w×h) for consistent units.
    const row: HeatmapTile[] = [];
    let rowWeight = 0; // sum of mkt_cap for tiles in this row
    let bestAspect = Infinity;

    for (const tile of remaining) {
      const weight = tile.mkt_cap ?? 1;
      const newRowWeight = rowWeight + weight;
      // Thickness of the row strip if we include this tile
      const rowThick = ((newRowWeight / total) * (W * H)) / dim;
      // Length this tile occupies along dim
      const tileLen = (weight / newRowWeight) * dim;
      const aspect = Math.max(rowThick / (tileLen || 1), (tileLen || 1) / (rowThick || 1));

      if (row.length > 0 && aspect > bestAspect) break;
      row.push(tile);
      rowWeight = newRowWeight;
      bestAspect = aspect;
    }

    if (!row.length) break;

    // Row thickness: fraction of total weight × full canvas side, clamped to available space.
    const rowThick = Math.min(
      isHorizontal ? h : w,
      Math.max(16, (rowWeight / total) * (isHorizontal ? H : W)),
    );

    // Lay tiles along `dim`, each proportional to its weight within the row.
    let pos = isHorizontal ? x : y;
    for (const tile of row) {
      const frac = (tile.mkt_cap ?? 1) / rowWeight;
      const len = frac * dim;
      rects.push({
        tile,
        x: isHorizontal ? pos : x,
        y: isHorizontal ? y : pos,
        w: isHorizontal ? len : rowThick,
        h: isHorizontal ? rowThick : len,
      });
      pos += len;
    }

    if (isHorizontal) {
      y += rowThick;
      h -= rowThick;
    } else {
      x += rowThick;
      w -= rowThick;
    }
    remaining = remaining.slice(row.length);
  }

  return rects;
}

// ---- Tooltip ----------------------------------------------------------------

function fmtMktCap(v: number): string {
  if (v >= 1e12) return `$${(v / 1e12).toFixed(2)}T`;
  if (v >= 1e9) return `$${(v / 1e9).toFixed(1)}B`;
  return `$${(v / 1e6).toFixed(0)}M`;
}

interface TooltipState {
  tile: HeatmapTile;
  x: number;
  y: number;
  containerW: number;
}

function HoverTooltip({ tile, x, y, containerW }: TooltipState) {
  const isUp = (tile.pct_chg ?? 0) >= 0;
  const flipX = x > containerW / 2;
  return (
    <div
      className="pointer-events-none absolute z-20 min-w-[160px] rounded-card border border-subtle bg-surface-raised/80 px-3 py-2.5 shadow-lg backdrop-blur-sm"
      style={{
        left: flipX ? x - 8 : x + 12,
        top: y + 12,
        transform: flipX ? "translateX(-100%)" : undefined,
      }}
    >
      <div className="flex items-baseline gap-2">
        <span className="font-mono text-dense font-bold text-primary">{tile.ticker}</span>
        {tile.pct_chg != null && (
          <span className={`text-micro font-semibold ${isUp ? "text-up" : "text-down"}`}>
            {tile.pct_chg >= 0 ? "+" : ""}
            {(tile.pct_chg * 100).toFixed(2)}%
          </span>
        )}
      </div>
      <p className="mt-0.5 text-micro text-secondary leading-tight">{tile.name}</p>
      {(tile.sector || tile.industry) && (
        <p className="mt-1 text-micro text-tertiary">
          {tile.sector}
          {tile.industry ? ` · ${tile.industry}` : ""}
        </p>
      )}
      <div className="mt-1.5 flex gap-3 text-micro tabular-nums">
        {tile.price != null && <span className="text-secondary">${tile.price.toFixed(2)}</span>}
        {tile.mkt_cap != null && <span className="text-tertiary">{fmtMktCap(tile.mkt_cap)}</span>}
      </div>
    </div>
  );
}

// ---- Heatmap component ------------------------------------------------------

interface HeatmapProps {
  tiles: HeatmapTile[];
  period: Period;
  onPeriodChange: (p: Period) => void;
}

export function Heatmap({ tiles, period, onPeriodChange }: HeatmapProps) {
  const W = 800;
  const H = 500;
  const containerRef = useRef<HTMLDivElement>(null);
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);

  const sorted = useMemo(
    () => [...tiles].sort((a, b) => (b.mkt_cap ?? 0) - (a.mkt_cap ?? 0)).slice(0, 200),
    [tiles],
  );

  // Two-pass layout: first pass finds which tiles are large enough to show a ticker,
  // second pass re-squarifies only those tiles so they fill the entire canvas.
  const { rects, omitted } = useMemo(() => {
    const firstPass = squarify(sorted, W, H);
    const keep = new Set(firstPass.filter((r) => r.w >= 28 && r.h >= 18).map((r) => r.tile.ticker));
    const visibleTiles = sorted.filter((t) => keep.has(t.ticker));
    return {
      rects: squarify(visibleTiles, W, H),
      omitted: sorted.length - visibleTiles.length,
    };
  }, [sorted]);

  function handleMouseMove(tile: HeatmapTile, e: React.MouseEvent) {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    setTooltip({ tile, x: e.clientX - rect.left, y: e.clientY - rect.top, containerW: rect.width });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <span className="text-dense text-secondary">Period:</span>
        {PERIODS.map((p) => (
          <button
            key={p.id}
            onClick={() => onPeriodChange(p.id)}
            className={cn(
              "rounded px-2 py-0.5 text-dense font-medium transition-colors",
              period === p.id
                ? "bg-brand text-on-brand"
                : "text-secondary hover:bg-surface-3 hover:text-primary",
            )}
          >
            {p.label}
          </button>
        ))}
      </div>
      <div ref={containerRef} className="relative w-full">
        {tooltip && <HoverTooltip {...tooltip} />}
        <div className="overflow-hidden rounded-card border border-subtle">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="w-full"
            style={{ aspectRatio: `${W}/${H}` }}
            aria-label="Market heatmap"
            onMouseLeave={() => setTooltip(null)}
          >
            {rects.map(({ tile, x, y, w, h }) => {
              const color = tile.pct_chg;
              const isUp = (color ?? 0) >= 0;
              const fill =
                color == null
                  ? "#2a2a2a"
                  : (color ?? 0) > 0.03
                    ? "#166534"
                    : (color ?? 0) > 0.01
                      ? "#14532d"
                      : (color ?? 0) > 0
                        ? "#052e16"
                        : (color ?? 0) > -0.01
                          ? "#450a0a"
                          : (color ?? 0) > -0.03
                            ? "#7f1d1d"
                            : "#991b1b";

              return (
                <g
                  key={tile.ticker}
                  onMouseMove={(e) => handleMouseMove(tile, e)}
                  style={{ cursor: "default" }}
                >
                  <rect
                    x={x + 0.5}
                    y={y + 0.5}
                    width={Math.max(0, w - 1)}
                    height={Math.max(0, h - 1)}
                    fill={fill}
                    rx={2}
                  />
                  {w > 30 && h > 20 && (
                    <text
                      x={x + w / 2}
                      y={y + h / 2 - (h > 36 ? 6 : 0)}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fontSize={Math.min(14, Math.max(8, w / 6))}
                      fill="white"
                      fontWeight="600"
                    >
                      {tile.ticker}
                    </text>
                  )}
                  {w > 40 && h > 36 && tile.pct_chg != null && (
                    <text
                      x={x + w / 2}
                      y={y + h / 2 + 10}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fontSize={Math.min(11, Math.max(7, w / 8))}
                      fill={isUp ? "#86efac" : "#fca5a5"}
                    >
                      {tile.pct_chg >= 0 ? "+" : ""}
                      {(tile.pct_chg * 100).toFixed(2)}%
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        </div>
      </div>
      {(omitted > 0 || tiles.length > 200) && (
        <p className="text-micro text-tertiary">
          {omitted > 0 && `${omitted} small-cap tiles omitted. `}
          {tiles.length > 200 && `Showing top 200 of ${tiles.length} classified securities.`}
        </p>
      )}
    </div>
  );
}
