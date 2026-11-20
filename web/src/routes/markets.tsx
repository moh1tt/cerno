// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/markets")({
  component: MarketsPage,
});

function MarketsPage() {
  return (
    <Placeholder
      title="Markets"
      description="Index and sector heatmaps, movers and breadth across the market."
      arrives="Phase 2"
      layout="markets"
    />
  );
}
