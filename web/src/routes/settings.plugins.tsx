// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Placeholder } from "../pages/placeholder";

export const Route = createFileRoute("/settings/plugins")({
  component: SettingsPluginsPage,
});

function SettingsPluginsPage() {
  return (
    <Placeholder
      title="Plugins"
      description="Installed provider plugins and their capabilities."
      arrives="Phase 3"
      layout="form"
    />
  );
}
