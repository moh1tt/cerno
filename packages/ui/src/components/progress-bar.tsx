// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

export type ProgressTone = "default" | "success" | "error" | "muted";

export interface ProgressBarProps {
  /** 0–1; `null` shows an indeterminate bar (size not known yet). */
  value: number | null;
  label: string;
  /** Spoken text, e.g. "120 of 500 symbols". Defaults to a percentage. */
  valueText?: string;
  tone?: ProgressTone;
  className?: string;
}

const TONE: Record<ProgressTone, string> = {
  default: "bg-accent",
  success: "bg-up",
  error: "bg-down",
  muted: "bg-tertiary",
};

/** Thin job/progress bar (§5.9 bootstrap checklist, §5.10 Jobs panel). */
export function ProgressBar({
  value,
  label,
  valueText,
  tone = "default",
  className,
}: ProgressBarProps) {
  const pct = value == null ? null : Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={pct ?? undefined}
      aria-valuetext={valueText ?? (pct == null ? "In progress" : `${pct}%`)}
      className={cn("relative h-1.5 w-full overflow-hidden rounded-full bg-hover", className)}
    >
      <div
        data-indeterminate={pct == null ? "" : undefined}
        className={cn(
          "absolute inset-y-0 left-0 rounded-full transition-[width] duration-(--duration-panel) ease-standard",
          TONE[tone],
          pct == null &&
            "w-1/3 animate-indeterminate motion-reduce:w-full motion-reduce:animate-none motion-reduce:opacity-40",
        )}
        style={pct == null ? undefined : { width: `${pct}%` }}
      />
    </div>
  );
}
