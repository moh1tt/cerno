// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Route skeletons: each section shows its final layout as skeletons (§1.7, no layout shift
 * later) plus a short note on what arrives and when.
 */
import type { ReactNode } from "react";

import { Skeleton, SkeletonText, cn } from "@cerno/ui";

export type Layout =
  | "home"
  | "markets"
  | "sectors"
  | "screener"
  | "table"
  | "portfolio"
  | "graph"
  | "feed"
  | "ticker"
  | "form";

function Card({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <div className={cn("rounded-card border border-subtle bg-surface p-4", className)}>
      {children ?? <SkeletonText lines={3} />}
    </div>
  );
}

function Rows({ n = 8 }: { n?: number }) {
  return (
    <div className="flex flex-col">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="flex h-row items-center gap-4 border-b border-subtle last:border-0">
          <Skeleton className="h-3 w-14" />
          <Skeleton className="h-3 flex-1" />
          <Skeleton className="h-3 w-16" />
          <Skeleton className="h-3 w-12" />
        </div>
      ))}
    </div>
  );
}

const LAYOUTS: Record<Layout, () => ReactNode> = {
  home: () => (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="h-40" />
        <Card className="h-40">
          <div className="grid grid-cols-4 gap-1.5">
            {Array.from({ length: 11 }, (_, i) => (
              <Skeleton key={i} className="h-9" />
            ))}
          </div>
        </Card>
        <Card className="h-40" />
      </div>
      <Card>
        <Rows n={5} />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="h-48" />
        <Card className="h-48" />
      </div>
    </div>
  ),
  markets: () => (
    <div className="flex flex-col gap-4">
      <Skeleton className="h-8 w-80" />
      <Skeleton className="h-[42vh] w-full rounded-card" />
      <div className="grid gap-4 lg:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <Card key={i}>
            <Rows n={6} />
          </Card>
        ))}
      </div>
    </div>
  ),
  sectors: () => (
    <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
      <Skeleton className="aspect-square max-h-[64vh] w-full rounded-card" />
      <Card>
        <Rows n={11} />
      </Card>
    </div>
  ),
  screener: () => (
    <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
      <Card className="hidden lg:block">
        <SkeletonText lines={8} />
      </Card>
      <div className="flex flex-col gap-3">
        <Skeleton className="h-10 w-full" />
        <Card>
          <Rows n={12} />
        </Card>
      </div>
    </div>
  ),
  table: () => (
    <Card>
      <Rows n={14} />
    </Card>
  ),
  portfolio: () => (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {Array.from({ length: 6 }, (_, i) => (
          <Card key={i} className="h-20">
            <Skeleton className="mb-2 h-3 w-16" />
            <Skeleton className="h-6 w-24" />
          </Card>
        ))}
      </div>
      <Skeleton className="h-64 w-full rounded-card" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="h-56" />
        <Card className="h-56" />
      </div>
    </div>
  ),
  graph: () => (
    <div className="grid h-[70vh] gap-4 lg:grid-cols-[260px_1fr_300px]">
      <Card className="hidden lg:block">
        <SkeletonText lines={9} />
      </Card>
      <Skeleton className="h-full w-full rounded-card" />
      <Card className="hidden lg:block">
        <SkeletonText lines={6} />
      </Card>
    </div>
  ),
  feed: () => (
    <div className="flex max-w-3xl flex-col gap-3">
      {Array.from({ length: 6 }, (_, i) => (
        <Card key={i}>
          <Skeleton className="mb-3 h-4 w-3/4" />
          <SkeletonText lines={2} />
        </Card>
      ))}
    </div>
  ),
  ticker: () => (
    <div className="flex flex-col gap-4">
      <div className="flex items-end gap-4">
        <Skeleton className="h-9 w-40" />
        <Skeleton className="h-5 w-24" />
      </div>
      <Skeleton className="h-8 w-96 max-w-full" />
      <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
        <Skeleton className="h-[52vh] w-full rounded-card" />
        <Card>
          <SkeletonText lines={10} />
        </Card>
      </div>
    </div>
  ),
  form: () => (
    <div className="flex max-w-2xl flex-col gap-3">
      {Array.from({ length: 5 }, (_, i) => (
        <Card key={i} className="flex items-center gap-4">
          <Skeleton className="size-8 rounded-button" />
          <div className="flex-1">
            <Skeleton className="mb-2 h-3 w-32" />
            <Skeleton className="h-3 w-56" />
          </div>
          <Skeleton className="h-7 w-20 rounded-button" />
        </Card>
      ))}
    </div>
  ),
};

export interface PlaceholderProps {
  title: ReactNode;
  /** What this screen will do, one sentence. */
  description: string;
  /** Roadmap phase/task that delivers it, e.g. "Phase 1 · P1-06". */
  arrives: string;
  layout: Layout;
  actions?: ReactNode;
}

/** Page header + layout-matching skeleton for sections that aren't built yet. */
export function Placeholder({ title, description, arrives, layout, actions }: PlaceholderProps) {
  return (
    <div className="flex flex-col gap-5 p-4 md:p-6">
      <PageHeader title={title} description={description} actions={actions}>
        <span className="rounded-chip border border-subtle px-1.5 text-micro text-tertiary">
          Coming in {arrives}
        </span>
      </PageHeader>
      <div aria-hidden className="pointer-events-none opacity-70">
        {LAYOUTS[layout]()}
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  children,
}: {
  title: ReactNode;
  description?: string;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start gap-3">
      <div className="flex min-w-0 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-panel font-semibold">{title}</h1>
          {children}
        </div>
        {description && <p className="max-w-2xl text-body text-secondary">{description}</p>}
      </div>
      {actions && <div className="ml-auto flex gap-2">{actions}</div>}
    </header>
  );
}
