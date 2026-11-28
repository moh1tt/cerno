// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { MarketsPage } from "../markets/markets-page";

export const Route = createFileRoute("/markets")({
  component: MarketsPage,
});
