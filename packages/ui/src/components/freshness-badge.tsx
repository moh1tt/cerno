// SPDX-License-Identifier: AGPL-3.0-or-later
import { Popover } from "radix-ui";

import { cn } from "../lib/cn";
import { ProviderBadge } from "./provider-badge";

export type Freshness =
  | { kind: "realtime" }
  | { kind: "delayed"; minutes: number }
  | { kind: "eod" }
  | { kind: "asof"; at: Date }
  | { kind: "demo" };

export interface FreshnessBadgeProps {
  freshness: Freshness;
  /** Provider that served the data; shown in a popover with the fetch time. */
  provider?: { id: string; name: string };
  fetchedAt?: Date;
  /** Time zone for "As of" times (default New York, labelled ET). */
  timeZone?: string;
  className?: string;
}

function zoneLabel(timeZone: string): string {
  return timeZone === "America/New_York" ? "ET" : timeZone;
}

function asOfText(at: Date, timeZone: string): string {
  const now = new Date();
  const sameDay =
    at.toLocaleDateString("en-US", { timeZone }) === now.toLocaleDateString("en-US", { timeZone });
  const time = at.toLocaleTimeString("en-US", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  if (sameDay) return `As of ${time} ${zoneLabel(timeZone)}`;
  const day = at.toLocaleDateString("en-US", { timeZone, month: "short", day: "numeric" });
  return `As of ${day}, ${time} ${zoneLabel(timeZone)}`;
}

export function freshnessLabel(f: Freshness, timeZone = "America/New_York"): string {
  switch (f.kind) {
    case "realtime":
      return "Real-time";
    case "delayed":
      return `Delayed ${f.minutes}m`;
    case "eod":
      return "EOD";
    case "asof":
      return asOfText(f.at, timeZone);
    case "demo":
      return "Demo";
  }
}

const DOT = {
  realtime: "bg-up",
  delayed: "bg-warn",
  eod: "bg-tertiary",
  asof: "bg-tertiary",
  demo: "bg-accent",
} as const;

/** "Real-time" · "Delayed 15m" · "EOD" · "As of 16:00 ET" (§3), with the provider on click. */
export function FreshnessBadge({
  freshness,
  provider,
  fetchedAt,
  timeZone = "America/New_York",
  className,
}: FreshnessBadgeProps) {
  const label = freshnessLabel(freshness, timeZone);
  const badge = (
    <>
      <span aria-hidden className={cn("size-1.5 rounded-full", DOT[freshness.kind])} />
      {label}
    </>
  );
  const base = cn(
    "inline-flex items-center gap-1 rounded-chip px-1.5 py-px text-micro font-medium text-secondary",
    "border border-subtle",
    className,
  );
  if (!provider) return <span className={base}>{badge}</span>;
  return (
    <Popover.Root>
      <Popover.Trigger className={cn(base, "hover:bg-hover")} aria-label={`${label}, source`}>
        {badge}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          sideOffset={6}
          collisionPadding={8}
          className="z-50 flex flex-col gap-1 rounded-button border border-subtle bg-elevated p-2.5 text-dense shadow-elevated"
        >
          <ProviderBadge id={provider.id} name={provider.name} detail={label} />
          {fetchedAt && (
            <span className="text-tertiary">
              Fetched {fetchedAt.toLocaleString("en-US", { timeZone })} {zoneLabel(timeZone)}
            </span>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
