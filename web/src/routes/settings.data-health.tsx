// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/settings/data-health")({
  component: SettingsDataHealthPage,
});

function SettingsDataHealthPage() {
  return (
    <Placeholder
      title="Data health"
      description="Every dataset with its freshness, row counts, provider and failed checks."
      arrives="Phase 1 · P1-02"
      layout="form"
    />
  );
}
