// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

export interface ProviderBadgeProps {
  /** Provider id, e.g. `finnhub`. */
  id: string;
  /** Display name, e.g. `Finnhub`. */
  name: string;
  /** Short freshness text, e.g. `Real-time`. */
  detail?: string;
  className?: string;
}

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

function tileColor(id: string): string {
  let hash = 0;
  for (const ch of id) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return TILE_COLORS[hash % TILE_COLORS.length] ?? "bg-cat-8";
}

/** Monogram tile + name (logos are not fetched: no third-party requests from the UI). */
export function ProviderBadge({ id, name, detail, className }: ProviderBadgeProps) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-dense", className)}>
      <span
        aria-hidden
        data-provider={id}
        className={cn(
          "grid size-4 place-items-center rounded-chip text-[9px] leading-none font-semibold text-canvas",
          tileColor(id),
        )}
      >
        {name.slice(0, 1).toUpperCase()}
      </span>
      <span className="font-medium text-primary">{name}</span>
      {detail && <span className="text-tertiary">· {detail}</span>}
    </span>
  );
}
