// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { WatchlistsPage } from "../watchlists/watchlists-page";

export const Route = createFileRoute("/watchlists")({
  component: WatchlistsPage,
});
