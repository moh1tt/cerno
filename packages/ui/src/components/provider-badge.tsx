// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";
import { Monogram } from "./monogram";

export interface ProviderBadgeProps {
  /** Provider id, e.g. `finnhub`. */
  id: string;
  /** Display name, e.g. `Finnhub`. */
  name: string;
  /** Short freshness text, e.g. `Real-time`. */
  detail?: string;
  className?: string;
}

/** Monogram tile + name (logos are not fetched: no third-party requests from the UI). */
export function ProviderBadge({ id, name, detail, className }: ProviderBadgeProps) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-dense", className)}>
      <Monogram id={id} label={name} size="xs" />
      <span className="font-medium text-primary">{name}</span>
      {detail && <span className="text-tertiary">· {detail}</span>}
    </span>
  );
}
