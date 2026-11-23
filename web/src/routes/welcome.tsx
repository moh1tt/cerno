// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { Welcome } from "../setup/welcome";

export const Route = createFileRoute("/welcome")({
  component: Welcome,
});
