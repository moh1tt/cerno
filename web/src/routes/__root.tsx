// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link, Outlet, createRootRoute } from "@tanstack/react-router";
import { Compass } from "lucide-react";

import { EmptyState } from "@cerno/ui";

import { AppShell } from "../shell/app-shell";

export const Route = createRootRoute({
  component: RootLayout,
  notFoundComponent: NotFound,
});

function RootLayout() {
  return (
    <AppShell>
      <Outlet />
    </AppShell>
  );
}

function NotFound() {
  return (
    <EmptyState
      icon={Compass}
      title="Nothing here"
      description="This page doesn't exist. Press ⌘K to search, or go back home."
      action={
        <Link to="/" className="text-body font-medium text-accent hover:underline">
          Go home
        </Link>
      }
      className="min-h-[60vh]"
    />
  );
}
