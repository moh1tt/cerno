// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";
import { useCallback } from "react";

import { TABS, type TabId } from "../ticker/tabs";
import { TickerPage } from "../ticker/ticker-page";

interface TickerSearch {
  tab?: TabId;
}

export const Route = createFileRoute("/t/$symbol")({
  validateSearch: (search: Record<string, unknown>): TickerSearch => {
    const tab = TABS.find((t) => t.id === search.tab && t.id !== "overview");
    return tab ? { tab: tab.id } : {};
  },
  component: TickerRoute,
});

function TickerRoute() {
  const { symbol } = Route.useParams();
  const { tab = "overview" } = Route.useSearch();
  const navigate = Route.useNavigate();
  const onTab = useCallback(
    (next: TabId) =>
      void navigate({ search: next === "overview" ? {} : { tab: next }, replace: true }),
    [navigate],
  );
  return <TickerPage key={symbol.toUpperCase()} symbol={symbol} tab={tab} onTab={onTab} />;
}
