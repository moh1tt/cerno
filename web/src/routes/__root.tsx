// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link, Outlet, createRootRoute, useNavigate, useRouterState } from "@tanstack/react-router";
import { Compass } from "lucide-react";
import { useEffect } from "react";

import { EmptyState, TooltipProvider } from "@cerno/ui";

import { useHealth } from "../lib/api/use-health";
import { useOnboarding } from "../lib/api/use-providers";
import { AppShell, usePrefsOnHtml } from "../shell/app-shell";

export const Route = createRootRoute({
  component: RootLayout,
  notFoundComponent: NotFound,
});

/** Full-screen routes rendered without the app shell (§5.9). */
export const BARE_ROUTES = ["/welcome", "/setup"];

/**
 * First run: opening Home on a fresh install shows the welcome screen once. Only when the
 * server says so (`status: "new"`) and no provider keys are set — an unreachable server or a
 * `.env` with keys goes straight in. Deep links are never redirected.
 */
function useFirstRunRedirect(pathname: string) {
  const navigate = useNavigate();
  const onboarding = useOnboarding();
  const health = useHealth();
  const firstRun =
    pathname === "/" && onboarding.data?.status === "new" && health.data?.mode === "demo";
  useEffect(() => {
    if (firstRun) void navigate({ to: "/welcome", replace: true });
  }, [firstRun, navigate]);
}

function RootLayout() {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  useFirstRunRedirect(pathname);
  if (BARE_ROUTES.includes(pathname)) return <BareLayout />;
  return (
    <AppShell>
      <Outlet />
    </AppShell>
  );
}

function BareLayout() {
  usePrefsOnHtml();
  return (
    <TooltipProvider>
      <Outlet />
    </TooltipProvider>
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
