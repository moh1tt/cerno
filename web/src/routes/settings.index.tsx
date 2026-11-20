// SPDX-License-Identifier: AGPL-3.0-or-later
import { Navigate, createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/settings/")({
  component: () => <Navigate to="/settings/providers" replace />,
});
