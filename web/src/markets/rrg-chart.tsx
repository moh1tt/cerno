// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Relative Rotation Graph (SM-11): SVG scatter with quadrant lines at (100, 100).
 * Each sector has a tail of weekly RS-Ratio × RS-Momentum points.
 */
import { useRef, useState } from "react";

import { EmptyState, Skeleton } from "@cerno/ui";

import { type RRGSectorData } from "../lib/api/use-markets";

const SECTOR_COLORS = [
  "#60a5fa",
  "#34d399",
  "#f59e0b",
  "#a78bfa",
  "#fb7185",
  "#38bdf8",
  "#4ade80",
  "#fbbf24",
  "#c084fc",
  "#f87171",
  "#22d3ee",
];

function quadrant(rr: number, rm: number): { label: string; color: string } {
  if (rr >= 100 && rm >= 100) return { label: "Leading", color: "#166534" };
  if (rr < 100 && rm >= 100) return { label: "Improving", color: "#1e40af" };
  if (rr < 100 && rm < 100) return { label: "Lagging", color: "#991b1b" };
  return { label: "Weakening", color: "#92400e" };
}

interface TooltipState {
  sector: RRGSectorData;
  color: string;
  x: number;
  y: number;
  containerW: number;
}

function RRGTooltip({ sector, color, x, y, containerW }: TooltipState) {
  const last = sector.tail[sector.tail.length - 1];
  if (!last) return null;
  const q = quadrant(last.rs_ratio, last.rs_momentum);
  const flipX = x > containerW / 2;
  return (
    <div
      className="pointer-events-none absolute z-20 min-w-[180px] rounded-card border border-subtle bg-surface-raised/80 px-3 py-2.5 shadow-lg backdrop-blur-sm"
      style={{
        left: flipX ? x - 8 : x + 12,
        top: y + 12,
        transform: flipX ? "translateX(-100%)" : undefined,
      }}
    >
      <div className="flex items-center gap-2">
        <div className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: color }} />
        <span className="text-dense font-semibold text-primary">{sector.sector_name}</span>
      </div>
      <div className="mt-1.5 flex items-center gap-1.5">
        <span
          className="rounded px-1.5 py-0.5 text-micro font-semibold"
          style={{ backgroundColor: q.color + "33", color: q.color }}
        >
          {q.label}
        </span>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-0.5 text-micro tabular-nums">
        <span className="text-tertiary">RS-Ratio</span>
        <span className="text-right text-secondary">{last.rs_ratio.toFixed(2)}</span>
        <span className="text-tertiary">RS-Momentum</span>
        <span className="text-right text-secondary">{last.rs_momentum.toFixed(2)}</span>
        <span className="text-tertiary">Week</span>
        <span className="text-right text-secondary">{last.week}</span>
      </div>
    </div>
  );
}

interface RRGChartProps {
  sectors: RRGSectorData[];
}

export function RRGChart({ sectors }: RRGChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);

  if (sectors.length === 0) {
    return (
      <EmptyState
        title="No RRG data"
        description="Requires weekly bar history. Runs after daily prices are synced."
      />
    );
  }

  // Compute viewbox based on actual data extent
  const allRR = sectors.flatMap((s) => s.tail.map((p) => p.rs_ratio));
  const allRM = sectors.flatMap((s) => s.tail.map((p) => p.rs_momentum));
  const pad = 2;
  const minX = Math.min(...allRR, 97) - pad;
  const maxX = Math.max(...allRR, 103) + pad;
  const minY = Math.min(...allRM, 97) - pad;
  const maxY = Math.max(...allRM, 103) + pad;
  const W = maxX - minX;
  const H = maxY - minY;

  const toSvg = (rr: number, rm: number): [number, number] => [
    ((rr - minX) / W) * 100,
    100 - ((rm - minY) / H) * 100,
  ];

  const q100x = ((100 - minX) / W) * 100;
  const q100y = 100 - ((100 - minY) / H) * 100;

  function handleMouseMove(sector: RRGSectorData, color: string, e: React.MouseEvent) {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    setTooltip({
      sector,
      color,
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
      containerW: rect.width,
    });
  }

  return (
    <div className="flex flex-col gap-4">
      <div ref={containerRef} className="relative mx-auto w-full max-w-2xl">
        {tooltip && <RRGTooltip {...tooltip} />}
        <svg
          viewBox="0 0 110 110"
          className="w-full rounded-card border border-subtle bg-surface-2"
          onMouseLeave={() => setTooltip(null)}
        >
          {/* Quadrant lines */}
          <line
            x1={q100x + 5}
            y1="5"
            x2={q100x + 5}
            y2="95"
            stroke="var(--color-subtle)"
            strokeWidth="0.3"
            strokeDasharray="2 2"
          />
          <line
            x1="5"
            y1={q100y + 5}
            x2="95"
            y2={q100y + 5}
            stroke="var(--color-subtle)"
            strokeWidth="0.3"
            strokeDasharray="2 2"
          />
          {/* Quadrant labels */}
          <text x="77" y="12" fontSize="4" fill="#166534" opacity="0.7">
            Leading
          </text>
          <text x="8" y="12" fontSize="4" fill="#1e40af" opacity="0.7">
            Improving
          </text>
          <text x="8" y="97" fontSize="4" fill="#991b1b" opacity="0.7">
            Lagging
          </text>
          <text x="72" y="97" fontSize="4" fill="#92400e" opacity="0.7">
            Weakening
          </text>
          {/* Axes labels */}
          <text x="53" y="104" fontSize="3.5" fill="var(--color-tertiary)" textAnchor="middle">
            RS-Ratio →
          </text>
          <text
            x="3"
            y="53"
            fontSize="3.5"
            fill="var(--color-tertiary)"
            textAnchor="middle"
            transform="rotate(-90, 3, 53)"
          >
            RS-Momentum ↑
          </text>
          {/* Sector tails + dots */}
          {sectors.map((sector, si) => {
            const color = SECTOR_COLORS[si % SECTOR_COLORS.length] ?? "#999";
            const tail = sector.tail;
            if (!tail.length) return null;

            const points = tail.map((p) => toSvg(p.rs_ratio, p.rs_momentum));
            const pathD = points
              .map(([px, py], i) => `${i === 0 ? "M" : "L"} ${px + 5} ${py + 5}`)
              .join(" ");
            const lastPt = points[points.length - 1] ?? [0, 0];
            const [lastX, lastY] = lastPt;
            const abbrev = sector.sector_id.slice(0, 4).toUpperCase();

            return (
              <g
                key={sector.sector_id}
                onMouseMove={(e) => handleMouseMove(sector, color, e)}
                style={{ cursor: "default" }}
              >
                {/* Invisible hit area over the tail */}
                <path d={pathD} fill="none" stroke="transparent" strokeWidth="4" />
                <path d={pathD} fill="none" stroke={color} strokeWidth="0.6" opacity="0.5" />
                {points.map(([px, py], i) => (
                  <circle
                    key={i}
                    cx={px + 5}
                    cy={py + 5}
                    r={i === points.length - 1 ? 1.5 : 0.8}
                    fill={color}
                    opacity={i === points.length - 1 ? 1 : 0.5}
                  />
                ))}
                <text x={lastX + 6.5} y={lastY + 5.5} fontSize="3" fill={color} fontWeight="600">
                  {abbrev}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      {/* Legend */}
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {sectors.map((sector, si) => (
          <div key={sector.sector_id} className="flex items-center gap-1.5">
            <div
              className="h-2 w-2 shrink-0 rounded-full"
              style={{ backgroundColor: SECTOR_COLORS[si % SECTOR_COLORS.length] }}
            />
            <span className="text-dense text-secondary">{sector.sector_name}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function RRGChartSkeleton() {
  return (
    <div className="flex flex-col gap-4">
      <Skeleton className="mx-auto aspect-square w-full max-w-2xl rounded-card" />
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {Array.from({ length: 11 }, (_, i) => (
          <Skeleton key={i} className="h-4 w-24 rounded" />
        ))}
      </div>
    </div>
  );
}
