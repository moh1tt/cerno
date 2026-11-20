// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

export type ConfidenceLevel = "high" | "med" | "low";

/** High ≥ 0.8 · Med ≥ 0.5 · Low below (docs/decisions.md, P0-07). */
export function confidenceLevel(confidence: number): ConfidenceLevel {
  if (confidence >= 0.8) return "high";
  if (confidence >= 0.5) return "med";
  return "low";
}

const LABEL = { high: "High", med: "Med", low: "Low" } as const;
const BARS = { high: 3, med: 2, low: 1 } as const;
const TONE = { high: "text-up", med: "text-warn", low: "text-down" } as const;

export interface ConfidencePillProps {
  /** 0–1. */
  confidence: number;
  className?: string;
}

/** For inferred data and graph edges: "High · 92%" with a 3-bar glyph (§3). */
export function ConfidencePill({ confidence, className }: ConfidencePillProps) {
  const c = Math.max(0, Math.min(1, confidence));
  const level = confidenceLevel(c);
  return (
    <span
      data-level={level}
      className={cn(
        "tnum inline-flex items-center gap-1.5 rounded-chip border border-subtle px-1.5 py-px",
        "text-micro font-medium text-secondary",
        className,
      )}
    >
      <span aria-hidden className="inline-flex h-2.5 items-end gap-px">
        {[1, 2, 3].map((bar) => (
          <span
            key={bar}
            className={cn(
              "w-0.5 rounded-full",
              bar <= BARS[level] ? `bg-current ${TONE[level]}` : "bg-strong",
            )}
            style={{ height: `${bar * 33}%` }}
          />
        ))}
      </span>
      {LABEL[level]} · {Math.round(c * 100)}%<span className="sr-only"> confidence</span>
    </span>
  );
}
