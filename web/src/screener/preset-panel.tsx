// SPDX-License-Identifier: AGPL-3.0-or-later
/** Preset screen library (SC-5). */
import { cn } from "@cerno/ui";

import { type Preset } from "../lib/api/use-screener";

interface PresetPanelProps {
  presets: Preset[];
  onSelect: (preset: Preset) => void;
  className?: string;
}

export function PresetPanel({ presets, onSelect, className }: PresetPanelProps) {
  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <p className="text-micro font-semibold uppercase tracking-wide text-tertiary">Presets</p>
      <div className="flex flex-wrap gap-2">
        {presets.map((p) => (
          <button
            key={p.id}
            onClick={() => onSelect(p)}
            title={p.description}
            className="rounded-full border border-subtle bg-surface-2 px-3 py-1 text-dense text-secondary transition-colors hover:border-brand hover:bg-brand/10 hover:text-brand"
          >
            {p.name}
          </button>
        ))}
      </div>
    </div>
  );
}
