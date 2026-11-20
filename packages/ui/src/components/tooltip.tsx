// SPDX-License-Identifier: AGPL-3.0-or-later
import { Tooltip as T } from "radix-ui";
import type { ReactNode } from "react";

import { cn } from "../lib/cn";

/** Wrap the app once so tooltips share open/close delays. */
export function TooltipProvider({ children }: { children: ReactNode }) {
  return (
    <T.Provider delayDuration={300} skipDelayDuration={150}>
      {children}
    </T.Provider>
  );
}

export interface TooltipProps {
  content: ReactNode;
  children: ReactNode;
  side?: "top" | "right" | "bottom" | "left";
  className?: string;
}

/** Hover/focus hint. `children` must be a single focusable element. */
export function Tooltip({ content, children, side = "top", className }: TooltipProps) {
  return (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content
          side={side}
          sideOffset={6}
          collisionPadding={8}
          className={cn(
            "z-50 max-w-72 rounded-button border border-subtle bg-elevated px-2.5 py-1.5",
            "text-dense text-primary shadow-elevated",
            className,
          )}
        >
          {content}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}
