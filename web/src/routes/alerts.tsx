// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/alerts")({
  component: AlertsPage,
});

function AlertsPage() {
  return (
    <Placeholder
      title="Alerts"
      description="Price, factor, news and filing alerts on your names."
      arrives="Phase 3"
      layout="feed"
    />
  );
}
