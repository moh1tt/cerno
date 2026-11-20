// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

export interface PercentileBarProps {
  /** Percentile 0–100 (higher = better). */
  value: number | null | undefined;
  /** Industry median percentile; drawn as a tick. */
  median?: number;
  label?: string;
  showValue?: boolean;
  className?: string;
}

/** Quintile bucket → heat colour: bottom fifth strongly down, top fifth strongly up. */
export function percentileBucket(value: number): 0 | 1 | 2 | 3 | 4 {
  const clamped = Math.max(0, Math.min(100, value));
  return Math.min(4, Math.floor(clamped / 20)) as 0 | 1 | 2 | 3 | 4;
}

// The middle bucket is neutral grey (not heat-0, which matches the track).
const BUCKET = ["bg-heat-n4", "bg-heat-n2", "bg-tertiary", "bg-heat-p2", "bg-heat-p4"] as const;
const clamp = (v: number) => Math.max(0, Math.min(100, v));

/** 0–100 bar with a marker and optional industry-median tick (§3). */
export function PercentileBar({
  value,
  median,
  label,
  showValue = true,
  className,
}: PercentileBarProps) {
  const has = value != null && !Number.isNaN(value);
  const pct = has ? clamp(value) : 0;
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <div
        role="meter"
        aria-label={label ?? "Percentile"}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={has ? Math.round(pct) : undefined}
        aria-valuetext={has ? `${Math.round(pct)}th percentile` : "No data"}
        className="relative h-1.5 min-w-16 flex-1 rounded-full bg-hover"
      >
        {has && (
          <>
            <div
              data-bucket={percentileBucket(pct)}
              className={cn(
                "absolute inset-y-0 left-0 rounded-full",
                BUCKET[percentileBucket(pct)],
              )}
              style={{ width: `${pct}%` }}
            />
            <div
              aria-hidden
              className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-primary"
              style={{ left: `${pct}%` }}
            />
          </>
        )}
        {median != null && (
          <div
            aria-hidden
            title={`Industry median: ${Math.round(clamp(median))}`}
            className="absolute -inset-y-1 w-px bg-secondary"
            style={{ left: `${clamp(median)}%` }}
          />
        )}
      </div>
      {showValue && (
        <span className="tnum w-7 text-right text-dense text-secondary">
          {has ? Math.round(pct) : "—"}
        </span>
      )}
    </div>
  );
}
