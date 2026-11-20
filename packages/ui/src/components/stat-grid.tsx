// SPDX-License-Identifier: AGPL-3.0-or-later
import type { ReactNode } from "react";

import { cn } from "../lib/cn";
import { Tooltip } from "./tooltip";

export interface StatItem {
  label: string;
  value: ReactNode;
  /** Definition shown on hover/focus of the label (metric registry text). */
  definition?: ReactNode;
  /** Optional sub-text under the value (e.g. "vs industry 18.2"). */
  hint?: ReactNode;
}

export interface StatGridProps {
  items: readonly StatItem[];
  columns?: 2 | 3 | 4;
  className?: string;
}

const COLS = { 2: "grid-cols-2", 3: "grid-cols-3", 4: "grid-cols-4" } as const;

/** Label/value pairs in 2–4 columns with hover definitions (§3). */
export function StatGrid({ items, columns = 2, className }: StatGridProps) {
  return (
    <dl className={cn("grid gap-x-6 gap-y-3", COLS[columns], className)}>
      {items.map((item) => (
        <div key={item.label} className="flex min-w-0 flex-col gap-0.5">
          <dt className="truncate text-dense text-secondary">
            {item.definition ? (
              <Tooltip content={item.definition}>
                <button
                  type="button"
                  className="cursor-help underline decoration-tertiary decoration-dotted underline-offset-4"
                >
                  {item.label}
                </button>
              </Tooltip>
            ) : (
              item.label
            )}
          </dt>
          <dd className="tnum truncate text-md font-medium text-primary">{item.value}</dd>
          {item.hint && <dd className="truncate text-micro text-tertiary">{item.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}
