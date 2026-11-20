// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link } from "@tanstack/react-router";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";

import { Tooltip, Wordmark, cn } from "@cerno/ui";

import { NAV, modKey } from "./commands";
import { useShell } from "./store";

/** Navigation list, shared by the sidebar and the mobile drawer. */
export function NavList({ compact, onNavigate }: { compact: boolean; onNavigate?: () => void }) {
  return (
    <ul className="flex flex-col gap-0.5">
      {NAV.map((item) => {
        const link = (
          <Link
            to={item.to}
            onClick={onNavigate}
            activeOptions={{ exact: item.to === "/" }}
            className={cn(
              "flex h-8 items-center gap-2.5 rounded-button px-2.5 text-body text-secondary",
              "transition-colors duration-(--duration-hover) hover:bg-hover hover:text-primary",
              "data-[status=active]:bg-hover data-[status=active]:font-medium data-[status=active]:text-primary",
              compact && "justify-center px-0",
            )}
            aria-label={compact ? item.label : undefined}
          >
            <item.icon aria-hidden className="size-4 shrink-0" strokeWidth={1.5} />
            {!compact && <span className="truncate">{item.label}</span>}
            {!compact && item.chord && (
              <kbd className="ml-auto font-mono text-micro text-tertiary">g {item.chord}</kbd>
            )}
          </Link>
        );
        return (
          <li key={item.to}>
            {compact ? (
              <Tooltip
                content={item.chord ? `${item.label} · g ${item.chord}` : item.label}
                side="right"
              >
                {link}
              </Tooltip>
            ) : (
              link
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Collapsible sidebar (§4): 224 px with labels, 56 px icons; icons-only below 1024 px. */
export function Sidebar() {
  const collapsed = useShell((s) => s.sidebarCollapsed);
  const toggle = useShell((s) => s.toggleSidebar);
  return (
    <nav
      aria-label="Main"
      className={cn(
        "hidden shrink-0 flex-col border-r border-subtle bg-surface md:flex",
        "transition-[width] duration-(--duration-panel) ease-standard",
        collapsed ? "w-14" : "w-14 lg:w-56",
      )}
    >
      <div className={cn("flex h-12 items-center px-4", collapsed && "justify-center px-0")}>
        <Link to="/" aria-label="Cerno home" className="rounded-button">
          <Wordmark markOnly className={cn(!collapsed && "lg:hidden")} />
          {!collapsed && <Wordmark className="hidden lg:inline-flex" />}
        </Link>
      </div>
      <div className="flex-1 overflow-y-auto px-2 py-2">
        {/* Labels only when expanded on wide screens */}
        <div className={cn(collapsed ? "block" : "block lg:hidden")}>
          <NavList compact />
        </div>
        {!collapsed && (
          <div className="hidden lg:block">
            <NavList compact={false} />
          </div>
        )}
      </div>
      <div className="hidden border-t border-subtle p-2 lg:block">
        <Tooltip content={`Toggle sidebar · ${modKey()} \\`} side="right">
          <button
            type="button"
            onClick={toggle}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className={cn(
              "flex h-8 w-full items-center gap-2.5 rounded-button px-2.5 text-dense text-tertiary hover:bg-hover hover:text-primary",
              collapsed && "justify-center px-0",
            )}
          >
            {collapsed ? (
              <PanelLeftOpen aria-hidden className="size-4" strokeWidth={1.5} />
            ) : (
              <>
                <PanelLeftClose aria-hidden className="size-4" strokeWidth={1.5} />
                Collapse
              </>
            )}
          </button>
        </Tooltip>
      </div>
    </nav>
  );
}
