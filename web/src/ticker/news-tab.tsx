// SPDX-License-Identifier: AGPL-3.0-or-later
import { useCallback } from "react";
import { useNavigate } from "@tanstack/react-router";

import { useTickerNews } from "../lib/api/use-news";
import { NewsFeedList } from "../news/news-feed";

interface NewsTabProps {
  symbol: string;
  /** Missing capabilities from the parent's useSecurity envelope. */
  missingCapabilities: readonly string[];
}

export function NewsTab({ symbol, missingCapabilities }: NewsTabProps) {
  const navigate = useNavigate();
  const newsQuery = useTickerNews(symbol, { limit: 100 });

  const addKey = useCallback(
    (provider?: string) =>
      void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} }),
    [navigate],
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <h2 className="text-section font-semibold text-primary">News &amp; Sentiment</h2>
        {newsQuery.data && newsQuery.data.total > 0 && (
          <span className="text-dense text-tertiary">{newsQuery.data.total} items</span>
        )}
      </div>
      <NewsFeedList
        query={newsQuery}
        missingCapabilities={missingCapabilities}
        showSymbols={false}
        onAddKey={addKey}
      />
    </div>
  );
}
