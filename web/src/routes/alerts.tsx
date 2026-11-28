// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { AlertsPage } from "../alerts/alerts-page";

export const Route = createFileRoute("/alerts")({
  component: AlertsPage,
});
