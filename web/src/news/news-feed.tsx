// SPDX-License-Identifier: AGPL-3.0-or-later
import { type UseQueryResult } from "@tanstack/react-query";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  Skeleton,
  type GateProvider,
  cn,
} from "@cerno/ui";

import type { NewsFeed, NewsItem } from "../lib/api/use-news";
import { StoryCard } from "./story-card";

const NEWS_PROVIDERS: readonly GateProvider[] = [
  { id: "marketaux", name: "Marketaux", note: "free key" },
  { id: "ir_rss", name: "IR RSS", note: "no key" },
];

interface NewsFeedProps {
  query: UseQueryResult<NewsFeed>;
  missingCapabilities?: readonly string[];
  showSymbols?: boolean;
  onAddKey?: ((provider?: string) => void) | undefined;
  className?: string;
}

export function NewsFeedList({
  query,
  missingCapabilities = [],
  showSymbols = true,
  onAddKey,
  className,
}: NewsFeedProps) {
  const missing = missingCapabilities.includes("news.headlines");

  if (missing) {
    return (
      <CapabilityGate
        missing
        capability="news.headlines"
        reason="Headlines and sentiment need a news provider."
        unlockedBy={NEWS_PROVIDERS}
        {...(onAddKey ? { onAddKey } : {})}
      />
    );
  }

  if (query.isPending) {
    return (
      <div className={cn("flex flex-col gap-2", className)}>
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} className="h-24 w-full rounded-card" />
        ))}
      </div>
    );
  }

  if (query.isError) {
    return (
      <ErrorState
        title="Couldn't load news"
        detail="The news service is unavailable. Try refreshing."
        onRetry={() => void query.refetch()}
      />
    );
  }

  const items: NewsItem[] = query.data?.items ?? [];

  if (items.length === 0) {
    return (
      <EmptyState
        title="No news yet"
        description="News arrives within 5 minutes once a provider is configured and tracked symbols are set."
      />
    );
  }

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {items.map((item) => (
        <StoryCard key={item.id} item={item} showSymbols={showSymbols} />
      ))}
    </div>
  );
}
