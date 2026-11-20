// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/settings/notifications")({
  component: SettingsNotificationsPage,
});

function SettingsNotificationsPage() {
  return (
    <Placeholder
      title="Notifications"
      description="Where alerts go: in-app, desktop, email or webhook."
      arrives="Phase 3"
      layout="form"
    />
  );
}
