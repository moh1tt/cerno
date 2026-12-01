// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link, Outlet, createFileRoute } from "@tanstack/react-router";

import { cn } from "@cerno/ui";

import { SETTINGS_NAV } from "../shell/commands";

export const Route = createFileRoute("/settings")({
  component: SettingsLayout,
});

function SettingsLayout() {
  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <nav
        aria-label="Settings"
        className="flex shrink-0 gap-1 overflow-x-auto border-b border-subtle bg-surface p-2 md:w-52 md:flex-col md:border-r md:border-b-0 md:p-3"
      >
        <h2 className="hidden px-2.5 pb-2 text-micro font-medium text-tertiary uppercase md:block">
          Settings
        </h2>
        {SETTINGS_NAV.map((n) => (
          <Link
            key={n.to}
            to={n.to}
            className={cn(
              "rounded-button px-2.5 py-1.5 text-body whitespace-nowrap text-secondary hover:bg-hover hover:text-primary",
              "data-[status=active]:bg-hover data-[status=active]:font-medium data-[status=active]:text-primary",
            )}
          >
            {n.label}
          </Link>
        ))}
      </nav>
      <div className="min-w-0 flex-1">
        <Outlet />
      </div>
    </div>
  );
}
