// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/graph")({
  component: GraphPage,
});

function GraphPage() {
  return (
    <Placeholder
      title="Graph Explorer"
      description="Suppliers, customers and competitors, tier 1/2/3, with SEC evidence for every edge."
      arrives="Phase 2"
      layout="graph"
    />
  );
}
