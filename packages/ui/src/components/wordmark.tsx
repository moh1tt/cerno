// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

/** Logo mark (§9), drawn from `assets/logo/favicon.svg`: an open "C" whose two nodes
 * connect to an accent hub. Ink follows `currentColor`, the hub and spokes the accent. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="4 4 56 56" aria-hidden className={cn("size-5 text-primary", className)}>
      <path
        d="M48.263 15.737A23 23 0 1 0 48.263 48.263"
        fill="none"
        stroke="currentColor"
        strokeWidth={7}
      />
      <g className="text-accent" stroke="currentColor" strokeWidth={4.5}>
        <line x1="32" y1="32" x2="48.263" y2="15.737" />
        <line x1="32" y1="32" x2="48.263" y2="48.263" />
      </g>
      <circle cx="48.263" cy="15.737" r="7.5" fill="currentColor" />
      <circle cx="48.263" cy="48.263" r="7.5" fill="currentColor" />
      <circle cx="32" cy="32" r="9" className="fill-accent" />
    </svg>
  );
}

/** Lowercase "cerno" wordmark with the logo mark; accessible name "Cerno". */
export function Wordmark({
  className,
  markOnly = false,
}: {
  className?: string;
  markOnly?: boolean;
}) {
  return (
    <span
      role="img"
      aria-label="Cerno"
      className={cn("inline-flex items-center gap-1.5 text-primary", className)}
    >
      <LogoMark />
      {!markOnly && (
        <span aria-hidden className="text-section font-semibold tracking-tight lowercase">
          cerno
        </span>
      )}
    </span>
  );
}
