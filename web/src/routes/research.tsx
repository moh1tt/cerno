// SPDX-License-Identifier: AGPL-3.0-or-later
import { useNavigate } from "@tanstack/react-router";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";

import { Button, cn } from "@cerno/ui";

import { useNewsFeed } from "../lib/api/use-news";
import { useCapabilities } from "../lib/api/use-providers";
import { NewsFeedList } from "../news/news-feed";
import { allWatchlistSymbols, useWatchlistStore } from "../watchlists/store";

export const Route = createFileRoute("/research")({
  component: ResearchPage,
});

function ResearchPage() {
  const navigate = useNavigate();
  const lists = useWatchlistStore((s) => s.lists);
  const allSymbols = allWatchlistSymbols(lists);

  // Per-list filter: empty = all watchlists
  const [activeList, setActiveList] = useState<string | null>(null);

  const filteredSymbols =
    activeList == null
      ? allSymbols
      : (lists.find((l) => l.id === activeList)?.symbols ?? []);

  const feedQuery = useNewsFeed(filteredSymbols, { limit: 150 });
  const caps = useCapabilities();
  // A capability is "missing" when no provider is configured for it.
  const missing: string[] = (caps.data ?? [])
    .filter((r) => r.providers.length === 0)
    .map((r) => r.capability);

  const addKey = (provider?: string) =>
    void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} });

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-section font-semibold text-primary">Research</h1>
        {feedQuery.data && filteredSymbols.length > 0 && (
          <span className="text-dense text-tertiary">
            {feedQuery.data.total} items · {filteredSymbols.length} symbols
          </span>
        )}
      </div>

      {/* Watchlist filter chips */}
      {lists.length > 0 && (
        <div className="-mx-1 flex flex-wrap gap-1">
          <button
            type="button"
            onClick={() => setActiveList(null)}
            className={cn(
              "rounded-button px-3 py-1 text-dense transition-colors",
              activeList == null
                ? "bg-accent text-white"
                : "text-secondary hover:bg-hover hover:text-primary",
            )}
          >
            All
          </button>
          {lists.map((list) => (
            <button
              key={list.id}
              type="button"
              onClick={() => setActiveList(list.id)}
              className={cn(
                "rounded-button px-3 py-1 text-dense transition-colors",
                activeList === list.id
                  ? "bg-accent text-white"
                  : "text-secondary hover:bg-hover hover:text-primary",
              )}
            >
              {list.name}
              <span className="ml-1 text-micro opacity-60">{list.symbols.length}</span>
            </button>
          ))}
        </div>
      )}

      {/* Empty watchlist state */}
      {allSymbols.length === 0 && (
        <div className="rounded-card border border-subtle bg-surface p-6 text-center">
          <p className="mb-3 text-body text-secondary">
            Add tickers to a watchlist to see their news here.
          </p>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void navigate({ to: "/watchlists" })}
          >
            Go to Watchlists
          </Button>
        </div>
      )}

      {allSymbols.length > 0 && (
        <NewsFeedList
          query={feedQuery}
          missingCapabilities={missing}
          showSymbols
          onAddKey={addKey}
        />
      )}
    </div>
  );
}
