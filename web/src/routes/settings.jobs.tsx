// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/settings/jobs")({
  component: SettingsJobsPage,
});

function SettingsJobsPage() {
  return (
    <Placeholder
      title="Jobs"
      description="Running and queued background jobs with progress and next run time."
      arrives="Phase 1 · P1-03"
      layout="form"
    />
  );
}
