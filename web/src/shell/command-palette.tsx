// SPDX-License-Identifier: AGPL-3.0-or-later
import { useNavigate } from "@tanstack/react-router";
import { Command } from "cmdk";
import {
  ArrowRight,
  Contrast,
  Keyboard,
  type LucideIcon,
  PanelLeft,
  Settings2,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useState } from "react";

import { cn } from "@cerno/ui";

import { NAV, SETTINGS_NAV, asTicker } from "./commands";
import { applyPrefs, useShell } from "./store";

function Item({
  value,
  keywords,
  icon: Icon,
  onSelect,
  children,
  hint,
}: {
  value: string;
  keywords?: string[];
  icon: LucideIcon;
  onSelect: () => void;
  children: React.ReactNode;
  hint?: string;
}) {
  return (
    <Command.Item
      value={value}
      {...(keywords ? { keywords } : {})}
      onSelect={onSelect}
      className={cn(
        "flex h-9 cursor-pointer items-center gap-2.5 rounded-button px-2.5 text-body text-secondary",
        "data-[selected=true]:bg-hover data-[selected=true]:text-primary",
      )}
    >
      <Icon aria-hidden className="size-4 shrink-0" strokeWidth={1.5} />
      <span className="truncate">{children}</span>
      {hint && <kbd className="ml-auto font-mono text-micro text-tertiary">{hint}</kbd>}
    </Command.Item>
  );
}

const GROUP =
  "[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-micro [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-tertiary";

/** ⌘K palette (§3 CommandPalette): tickers, screens, settings and actions. */
export function CommandPalette() {
  const open = useShell((s) => s.paletteOpen);
  const setOpen = useShell((s) => s.setPaletteOpen);
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const ticker = asTicker(query);

  const run = (fn: () => void) => {
    setOpen(false);
    setQuery("");
    fn();
  };
  const go = (to: string, params?: Record<string, string>) =>
    run(() => void navigate({ to, ...(params ? { params } : {}) }));
  const cycleTheme = () =>
    run(() => {
      const s = useShell.getState();
      const theme = s.theme === "dark" ? "light" : s.theme === "light" ? "system" : "dark";
      s.setPref("theme", theme);
      applyPrefs({ ...s, theme });
    });

  return (
    <Command.Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) setQuery("");
      }}
      label="Command palette"
      overlayClassName="fixed inset-0 z-40 bg-canvas/70"
      contentClassName={cn(
        "fixed top-[12vh] left-1/2 z-50 w-[min(640px,calc(100vw-2rem))] -translate-x-1/2",
        "overflow-hidden rounded-modal border border-subtle bg-elevated shadow-elevated",
      )}
    >
      <Command.Input
        value={query}
        onValueChange={setQuery}
        placeholder="Search tickers, screens, commands…"
        className="h-12 w-full border-b border-subtle bg-transparent px-4 text-md text-primary outline-none placeholder:text-tertiary"
      />
      <Command.List className="max-h-[min(420px,60vh)] overflow-y-auto p-1.5">
        <Command.Empty className="px-3 py-6 text-center text-body text-tertiary">
          No matches. Type a ticker like NVDA to open it.
        </Command.Empty>
        {ticker && (
          <Command.Group heading="Ticker" className={GROUP} forceMount>
            <Item
              value={`ticker ${ticker}`}
              icon={TrendingUp}
              onSelect={() => go("/t/$symbol", { symbol: ticker })}
            >
              Open {ticker}
            </Item>
          </Command.Group>
        )}
        <Command.Group heading="Go to" className={GROUP}>
          {NAV.map((n) => (
            <Item
              key={n.to}
              value={n.label}
              keywords={n.keywords ?? []}
              icon={n.icon}
              onSelect={() => go(n.to)}
              {...(n.chord ? { hint: `g ${n.chord}` } : {})}
            >
              {n.label}
            </Item>
          ))}
        </Command.Group>
        <Command.Group heading="Settings" className={GROUP}>
          {SETTINGS_NAV.map((n) => (
            <Item
              key={n.to}
              value={`Settings ${n.label}`}
              keywords={n.keywords ?? []}
              icon={Settings2}
              onSelect={() => go(n.to)}
            >
              Settings › {n.label}
            </Item>
          ))}
        </Command.Group>
        <Command.Group heading="Actions" className={GROUP}>
          <Item
            value="Ask Copilot"
            icon={Sparkles}
            hint="⌘ J"
            onSelect={() => run(() => useShell.getState().setCopilotOpen(true))}
          >
            Ask Copilot…
          </Item>
          <Item
            value="Change theme"
            keywords={["dark", "light", "system"]}
            icon={Contrast}
            onSelect={cycleTheme}
          >
            Change theme (dark → light → system)
          </Item>
          <Item
            value="Toggle sidebar"
            icon={PanelLeft}
            hint="⌘ \"
            onSelect={() => run(() => useShell.getState().toggleSidebar())}
          >
            Toggle sidebar
          </Item>
          <Item
            value="Keyboard shortcuts"
            icon={Keyboard}
            hint="?"
            onSelect={() => run(() => useShell.getState().setShortcutsOpen(true))}
          >
            Keyboard shortcuts
          </Item>
          <Item
            value="Connect data provider"
            keywords={["keys", "api", "live", "setup", "wizard"]}
            icon={ArrowRight}
            onSelect={() => go("/setup")}
          >
            Connect a data provider
          </Item>
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  );
}
