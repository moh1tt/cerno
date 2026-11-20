// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/portfolio")({
  component: PortfolioPage,
});

function PortfolioPage() {
  return (
    <Placeholder
      title="Portfolio"
      description="Holdings, P&L vs SPY, factor exposure and hidden supply-chain dependencies."
      arrives="Phase 3"
      layout="portfolio"
    />
  );
}
