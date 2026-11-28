// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Relative Rotation Graph (SM-11): SVG scatter with quadrant lines at (100, 100).
 * Each sector has a tail of weekly RS-Ratio × RS-Momentum points.
 */
import { EmptyState, Skeleton } from "@cerno/ui";

import { type RRGSectorData } from "../lib/api/use-markets";


const SECTOR_COLORS = [
  "#60a5fa", "#34d399", "#f59e0b", "#a78bfa", "#fb7185",
  "#38bdf8", "#4ade80", "#fbbf24", "#c084fc", "#f87171",
  "#22d3ee",
];

interface RRGChartProps {
  sectors: RRGSectorData[];
}

export function RRGChart({ sectors }: RRGChartProps) {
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

  // Convert data coords to SVG coords (Y is inverted: high RS-Momentum = top)
  const toSvg = (rr: number, rm: number): [number, number] => [
    ((rr - minX) / W) * 100,
    100 - ((rm - minY) / H) * 100,
  ];

  const q100x = ((100 - minX) / W) * 100;
  const q100y = 100 - ((100 - minY) / H) * 100;

  return (
    <div className="flex flex-col gap-3">
      <svg viewBox="0 0 110 110" className="w-full max-w-xl rounded-card border border-subtle bg-surface-2">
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
        <text x="77" y="12" fontSize="4" fill="#166534" opacity="0.7">Leading</text>
        <text x="8" y="12" fontSize="4" fill="#1e40af" opacity="0.7">Improving</text>
        <text x="8" y="97" fontSize="4" fill="#991b1b" opacity="0.7">Lagging</text>
        <text x="72" y="97" fontSize="4" fill="#92400e" opacity="0.7">Weakening</text>
        {/* Axes labels */}
        <text x="53" y="104" fontSize="3.5" fill="var(--color-tertiary)" textAnchor="middle">
          RS-Ratio →
        </text>
        <text x="3" y="53" fontSize="3.5" fill="var(--color-tertiary)" textAnchor="middle"
          transform="rotate(-90, 3, 53)">
          RS-Momentum ↑
        </text>
        {/* Sector tails + dots */}
        {sectors.map((sector, si) => {
          const color = SECTOR_COLORS[si % SECTOR_COLORS.length];
          const tail = sector.tail;
          if (!tail.length) return null;

          const points = tail.map((p) => toSvg(p.rs_ratio, p.rs_momentum));
          const pathD = points.map(([px, py], i) =>
            `${i === 0 ? "M" : "L"} ${px + 5} ${py + 5}`
          ).join(" ");

          const lastPt = points[points.length - 1] ?? [0, 0];
          const [lastX, lastY] = lastPt;
          const abbrev = sector.sector_id.slice(0, 4).toUpperCase();

          return (
            <g key={sector.sector_id}>
              <path
                d={pathD}
                fill="none"
                stroke={color}
                strokeWidth="0.6"
                opacity="0.5"
              />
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
              <text
                x={lastX + 6.5}
                y={lastY + 5.5}
                fontSize="3"
                fill={color}
                fontWeight="600"
              >
                {abbrev}
              </text>
            </g>
          );
        })}
      </svg>
      {/* Legend */}
      <div className="flex flex-wrap gap-3">
        {sectors.map((sector, si) => (
          <div key={sector.sector_id} className="flex items-center gap-1.5">
            <div
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: SECTOR_COLORS[si % SECTOR_COLORS.length] }}
            />
            <span className="text-micro text-secondary">{sector.sector_name}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function RRGChartSkeleton() {
  return <Skeleton className="aspect-square w-full max-w-xl rounded-card" />;
}
