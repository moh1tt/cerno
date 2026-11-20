// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/screener")({
  component: ScreenerPage,
});

function ScreenerPage() {
  return (
    <Placeholder
      title="Screener"
      description="Filter the universe with factor queries, then save, backtest or alert on new entries."
      arrives="Phase 2"
      layout="screener"
    />
  );
}
