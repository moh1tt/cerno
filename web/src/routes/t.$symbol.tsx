// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/t/$symbol")({
  component: TickerPage,
});

function TickerPage() {
  const { symbol } = Route.useParams();
  return (
    <Placeholder
      title={<span className="font-mono">{symbol.toUpperCase()}</span>}
      description="Equity workspace: price and chart, fundamentals, valuation, peers, filings, ownership and news."
      arrives="Phase 1 · P1-06"
      layout="ticker"
    />
  );
}
