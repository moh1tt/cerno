// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Market heatmap treemap (SM-2). CSS-based squarified layout; ECharts canvas can replace
 * this when added to the dependency tree for 500-tile 30fps performance.
 */
import { useMemo } from "react";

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

  while (remaining.length > 0 && w > 0 && h > 0) {
    const isHorizontal = w >= h;
    const dim = isHorizontal ? w : h;
    const otherDim = isHorizontal ? h : w;
    const areaLeft = w * h;
    const areaTotal = tiles.reduce((s, t) => s + (t.mkt_cap ?? 1), 0);

    // Greedy row: add tiles until aspect ratio worsens
    const row: HeatmapTile[] = [];
    let rowArea = 0;
    let bestAspect = Infinity;

    for (const tile of remaining) {
      const tileWeight = (tile.mkt_cap ?? 1) / areaTotal;
      const tileArea = tileWeight * W * H;
      const newRowArea = rowArea + tileArea;
      const rowFrac = newRowArea / areaLeft;
      const rowThick = rowFrac * dim;
      const tileLen = (tileArea / (rowThick || 1));
      const aspect = Math.max(rowThick / (tileLen || 1), (tileLen || 1) / rowThick);

      if (row.length > 0 && aspect > bestAspect) break;
      row.push(tile);
      rowArea = newRowArea;
      bestAspect = aspect;
    }

    if (!row.length) break;

    const fixedRowThick = Math.min(isHorizontal ? h : w, Math.max(20, (areaLeft / total) * otherDim));

    let pos = isHorizontal ? x : y;
    for (const tile of row) {
      const frac = (tile.mkt_cap ?? 1) / rowArea;
      const len = frac * dim;
      rects.push({
        tile,
        x: isHorizontal ? x : pos,
        y: isHorizontal ? pos : y,
        w: isHorizontal ? len : fixedRowThick,
        h: isHorizontal ? fixedRowThick : len,
      });
      pos += len;
    }

    if (isHorizontal) {
      y += fixedRowThick;
      h -= fixedRowThick;
    } else {
      x += fixedRowThick;
      w -= fixedRowThick;
    }
    remaining = remaining.slice(row.length);
  }

  return rects;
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

  const sorted = useMemo(
    () => [...tiles].sort((a, b) => (b.mkt_cap ?? 0) - (a.mkt_cap ?? 0)).slice(0, 200),
    [tiles],
  );

  const rects = useMemo(() => squarify(sorted, W, H), [sorted]);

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
      <div className="relative w-full overflow-hidden rounded-card border border-subtle">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full"
          style={{ aspectRatio: `${W}/${H}` }}
          aria-label="Market heatmap"
        >
          {rects.map(({ tile, x, y, w, h }) => {
            const color = tile.pct_chg;
            const isUp = (color ?? 0) >= 0;
            const fill = color == null
              ? "#2a2a2a"
              : (color ?? 0) > 0.03 ? "#166534"
              : (color ?? 0) > 0.01 ? "#14532d"
              : (color ?? 0) > 0 ? "#052e16"
              : (color ?? 0) > -0.01 ? "#450a0a"
              : (color ?? 0) > -0.03 ? "#7f1d1d"
              : "#991b1b";

            return (
              <g key={tile.ticker}>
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
      {tiles.length > 200 && (
        <p className="text-micro text-tertiary">
          Showing top 200 by market cap of {tiles.length} classified securities.
        </p>
      )}
    </div>
  );
}
