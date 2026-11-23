// SPDX-License-Identifier: AGPL-3.0-or-later
import { AlertTriangle, Loader2 } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "../lib/cn";

export type MarketState = "open" | "pre" | "post" | "closed";
export type StreamState = "live" | "delayed" | "polling" | "demo" | "off";

export interface StatusBarProps {
  market?: { state: MarketState; label?: string };
  stream?: { state: StreamState; provider?: string; symbols?: number; detail?: string };
  jobs?: { running: number; queued?: number; onClick?: () => void };
  warnings?: readonly string[];
  version?: string;
  /** Extra items on the right, before the version. */
  children?: ReactNode;
  className?: string;
}

const MARKET = {
  open: { text: "Market open", dot: "bg-up" },
  pre: { text: "Pre-market", dot: "bg-warn" },
  post: { text: "After hours", dot: "bg-warn" },
  closed: { text: "Market closed", dot: "bg-tertiary" },
} as const;

const STREAM = {
  live: { text: "Live", dot: "bg-up" },
  delayed: { text: "Delayed", dot: "bg-warn" },
  polling: { text: "Polling", dot: "bg-warn" },
  demo: { text: "Demo replay", dot: "bg-accent" },
  off: { text: "Stream off", dot: "bg-tertiary" },
} as const;

function Item({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn("inline-flex items-center gap-1.5", className)}>{children}</span>;
}

function Dot({ className }: { className: string }) {
  return <span aria-hidden className={cn("size-1.5 rounded-full", className)} />;
}

/** 24 px bottom bar: market · stream · jobs · budget warnings · version (§5.11). */
export function StatusBar({
  market,
  stream,
  jobs,
  warnings = [],
  version,
  children,
  className,
}: StatusBarProps) {
  const streamText = stream
    ? [
        STREAM[stream.state].text,
        stream.provider,
        stream.detail,
        stream.symbols != null
          ? `${stream.symbols} symbol${stream.symbols === 1 ? "" : "s"}`
          : undefined,
      ]
        .filter(Boolean)
        .join(" · ")
    : null;
  return (
    <footer
      // Deliberately not a live region: it changes constantly (§8, no noisy announcements).
      aria-label="System status"
      className={cn(
        "flex h-6 shrink-0 items-center gap-4 border-t border-subtle bg-surface px-3",
        "text-micro text-tertiary select-none",
        className,
      )}
    >
      {market && (
        <Item>
          <Dot className={MARKET[market.state].dot} />
          {market.label ?? MARKET[market.state].text}
        </Item>
      )}
      {stream && streamText && (
        <Item>
          <Dot className={STREAM[stream.state].dot} />
          {streamText}
        </Item>
      )}
      {jobs && jobs.running + (jobs.queued ?? 0) > 0 && (
        <button
          type="button"
          onClick={jobs.onClick}
          className="inline-flex items-center gap-1.5 hover:text-primary"
        >
          <Loader2 aria-hidden className="size-3 animate-spin" />
          {jobs.running} running{jobs.queued ? ` · ${jobs.queued} queued` : ""}
        </button>
      )}
      {warnings.map((w) => (
        <Item key={w} className="text-warn">
          <AlertTriangle aria-hidden className="size-3" />
          {w}
        </Item>
      ))}
      <span className="flex-1" />
      {children}
      {version && <span className="tnum">v{version}</span>}
    </footer>
  );
}
