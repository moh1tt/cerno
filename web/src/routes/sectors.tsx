// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { SectorsPage } from "../markets/sectors-page";

export const Route = createFileRoute("/sectors")({
  component: SectorsPage,
});
