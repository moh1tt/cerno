// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";
import { direction, formatPercent, formatSigned } from "../lib/format";

export interface DeltaBadgeProps {
  /** Change value; percent units when `kind="percent"` (1.24 → +1.24%). */
  value: number | null | undefined;
  kind?: "percent" | "absolute";
  digits?: number;
  /** ▲/▼ glyph, so direction never relies on colour alone. */
  glyph?: boolean;
  variant?: "text" | "pill";
  className?: string;
}

const TONE = { up: "text-up", down: "text-down", flat: "text-secondary" } as const;
const GLYPH = { up: "▲", down: "▼", flat: "" } as const;
const WORD = { up: "up", down: "down", flat: "unchanged" } as const;

/** Signed change in up/down colour; always carries a sign (§2.1 colour-blind safety). */
export function DeltaBadge({
  value,
  kind = "percent",
  digits = 2,
  glyph = false,
  variant = "text",
  className,
}: DeltaBadgeProps) {
  const dir = direction(value, digits);
  const text = kind === "percent" ? formatPercent(value, digits) : formatSigned(value, digits);
  return (
    <span
      title={value == null || Number.isNaN(value) ? undefined : WORD[dir]}
      data-direction={dir}
      className={cn(
        "tnum inline-flex items-center gap-0.5 font-medium whitespace-nowrap",
        variant === "text" && TONE[dir],
        // Pills: primary text on a soft tint (AA in both themes); the glyph carries colour.
        variant === "pill" && "rounded-chip px-1.5 py-px text-primary",
        variant === "pill" && dir === "up" && "bg-tint-up",
        variant === "pill" && dir === "down" && "bg-tint-down",
        variant === "pill" && dir === "flat" && "bg-hover text-secondary",
        className,
      )}
    >
      {glyph && GLYPH[dir] && (
        <span aria-hidden className={cn("text-[0.75em]", TONE[dir])}>
          {GLYPH[dir]}
        </span>
      )}
      <span>{text}</span>
    </span>
  );
}
