// SPDX-License-Identifier: AGPL-3.0-or-later
import { cn } from "../lib/cn";

/** Logo mark: a lens of concentric arcs (§9). */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      aria-hidden
      className={cn("size-5 text-accent", className)}
    >
      <path d="M4.5 12a7.5 7.5 0 0 1 15 0" />
      <path d="M7.5 12a4.5 4.5 0 0 1 9 0" opacity={0.75} />
      <path d="M10.5 12a1.5 1.5 0 0 1 3 0" opacity={0.5} />
      <path d="M4.5 15.5h15" />
      <path d="M8 19h8" opacity={0.6} />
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
