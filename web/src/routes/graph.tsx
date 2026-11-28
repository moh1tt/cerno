// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { GraphPage } from "../graph/graph-page";

export const Route = createFileRoute("/graph")({
  component: GraphPage,
});
