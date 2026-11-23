// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

const TILE_COLORS = [
  "bg-cat-1",
  "bg-cat-2",
  "bg-cat-3",
  "bg-cat-4",
  "bg-cat-5",
  "bg-cat-6",
  "bg-cat-7",
  "bg-cat-8",
] as const;

/** A stable categorical colour for an id (same id → same colour, in both themes). */
export function tileColor(id: string): string {
  let hash = 0;
  for (const ch of id) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return TILE_COLORS[hash % TILE_COLORS.length] ?? "bg-cat-8";
}

export interface MonogramProps {
  /** Seeds the colour, e.g. a ticker or provider id. */
  id: string;
  /** Text to take the letter from; defaults to `id`. */
  label?: string;
  size?: "xs" | "sm" | "md";
  className?: string;
}

const SIZES = {
  xs: "size-4 text-[9px]",
  sm: "size-6 text-micro",
  md: "size-8 text-dense",
} as const;

/**
 * Coloured letter tile standing in for a logo (§2 "fallback monogram tile"). Logos aren't
 * fetched: the UI makes no third-party requests.
 */
export function Monogram({ id, label, size = "sm", className }: MonogramProps) {
  const letter = (label ?? id)
    .replace(/[^\p{L}\p{N}]/gu, "")
    .slice(0, 1)
    .toUpperCase();
  return (
    <span
      aria-hidden
      data-monogram={id}
      className={cn(
        "grid shrink-0 place-items-center rounded-chip leading-none font-semibold text-canvas",
        SIZES[size],
        tileColor(id),
        className,
      )}
    >
      {letter || "?"}
    </span>
  );
}
