// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { ScreenerPage } from "../screener/screener-page";

export const Route = createFileRoute("/screener")({
  component: ScreenerPage,
});
