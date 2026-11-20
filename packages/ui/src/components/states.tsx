// SPDX-License-Identifier: AGPL-3.0-or-later
import { AlertTriangle, Inbox, type LucideIcon } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";

import { cn } from "../lib/cn";
import { Button } from "./button";

export interface SkeletonProps {
  className?: string;
  style?: CSSProperties;
}

/** Placeholder block; size it to match the final layout (no layout shift, §1.7). */
export function Skeleton({ className, style }: SkeletonProps) {
  return (
    <div
      aria-hidden
      data-skeleton=""
      className={cn("animate-shimmer rounded-chip bg-subtle", className)}
      style={style}
    />
  );
}

/** Lines of text-height skeletons; the last one is shorter. */
export function SkeletonText({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div aria-hidden className={cn("flex flex-col gap-2", className)}>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton
          key={i}
          className={cn("h-3", i === lines - 1 && lines > 1 ? "w-3/5" : "w-full")}
        />
      ))}
    </div>
  );
}

/** Wrapper that announces loading once to assistive tech while skeletons show. */
export function Loading({ label = "Loading", children }: { label?: string; children: ReactNode }) {
  return (
    <div role="status" aria-busy="true" aria-label={label}>
      {children}
    </div>
  );
}

export interface EmptyStateProps {
  title: string;
  description?: ReactNode | undefined;
  icon?: LucideIcon | undefined;
  action?: ReactNode | undefined;
  className?: string | undefined;
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 px-6 py-10 text-center",
        className,
      )}
    >
      <Icon aria-hidden className="size-5 text-tertiary" strokeWidth={1.5} />
      <p className="text-md font-medium text-primary">{title}</p>
      {description && <p className="max-w-sm text-body text-secondary">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export interface ErrorStateProps {
  title?: string;
  /** Plain-language detail; never a stack trace. */
  detail?: ReactNode;
  onRetry?: () => void;
  className?: string;
}

export function ErrorState({
  title = "Couldn't load this",
  detail,
  onRetry,
  className,
}: ErrorStateProps) {
  return (
    <div role="alert" className={cn("contents")}>
      <EmptyState
        icon={AlertTriangle}
        title={title}
        description={detail}
        action={
          onRetry && (
            <Button size="sm" onClick={onRetry}>
              Try again
            </Button>
          )
        }
        className={className}
      />
    </div>
  );
}
