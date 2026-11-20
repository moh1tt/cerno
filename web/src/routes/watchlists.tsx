// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/watchlists")({
  component: WatchlistsPage,
});

function WatchlistsPage() {
  return (
    <Placeholder
      title="Watchlists"
      description="Live, virtualized lists with configurable columns."
      arrives="Phase 1 · P1-08"
      layout="table"
    />
  );
}
