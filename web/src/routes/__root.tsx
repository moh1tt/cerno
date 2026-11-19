// SPDX-License-Identifier: AGPL-3.0-or-later
import { Outlet, createRootRoute } from "@tanstack/react-router";

export const Route = createRootRoute({
  component: RootLayout,
});

function RootLayout() {
  // The full app shell (sidebar, top bar, ⌘K, status bar) arrives in P0-07.
  return <Outlet />;
}
