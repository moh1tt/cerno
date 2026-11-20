// SPDX-License-Identifier: AGPL-3.0-or-later
import { PlugZap } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "../lib/cn";
import { Button } from "./button";
import { ProviderBadge } from "./provider-badge";

export interface GateProvider {
  id: string;
  name: string;
  /** e.g. "free key". */
  note?: string;
}

export interface CapabilityGateProps {
  /** Capability id from `meta.missing_capabilities`, e.g. `news.headlines`. */
  capability: string;
  /** True when the capability is missing: render the gate instead of children. */
  missing: boolean;
  /** One sentence on what this panel needs, e.g. "Headlines need a news provider." */
  reason: string;
  /** Providers that would unlock it, best first. */
  unlockedBy?: readonly GateProvider[];
  /** Deep-link into the setup wizard row for a provider (or the wizard if none given). */
  onAddKey?: (providerId?: string) => void;
  children?: ReactNode;
  className?: string;
}

/** Graceful degradation: name the missing capability and how to unlock it (§5.11). */
export function CapabilityGate({
  capability,
  missing,
  reason,
  unlockedBy = [],
  onAddKey,
  children,
  className,
}: CapabilityGateProps) {
  if (!missing) return <>{children}</>;
  return (
    <section
      aria-label="Data source needed"
      data-capability={capability}
      className={cn(
        "flex flex-col items-center gap-3 rounded-card border border-dashed border-strong px-6 py-8 text-center",
        className,
      )}
    >
      <PlugZap aria-hidden className="size-5 text-accent" strokeWidth={1.5} />
      <p className="max-w-sm text-md text-primary">{reason}</p>
      {unlockedBy.length > 0 && (
        <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1.5" aria-label="Unlocked by">
          {unlockedBy.map((p) => (
            <li key={p.id}>
              <ProviderBadge id={p.id} name={p.name} {...(p.note ? { detail: p.note } : {})} />
            </li>
          ))}
        </ul>
      )}
      <code className="font-mono text-micro text-tertiary">{capability}</code>
      {onAddKey && (
        <Button variant="primary" size="sm" onClick={() => onAddKey(unlockedBy[0]?.id)}>
          Add key
        </Button>
      )}
    </section>
  );
}
