// SPDX-License-Identifier: AGPL-3.0-or-later
import { type ReactNode, useEffect } from "react";

import { TooltipProvider } from "@cerno/ui";

import { CommandPalette } from "./command-palette";
import { CopilotDrawer, DemoBanner, ShellStatusBar, ShortcutSheet } from "./panels";
import { Sidebar } from "./sidebar";
import { applyPrefs, useShell } from "./store";
import { TopBar } from "./top-bar";
import { useShortcuts } from "./use-shortcuts";

/** Apply theme/density/palette preferences to <html>; used by the shell and bare routes. */
export function usePrefsOnHtml() {
  const theme = useShell((s) => s.theme);
  const density = useShell((s) => s.density);
  const colorBlind = useShell((s) => s.colorBlind);
  useEffect(() => {
    applyPrefs({ theme, density, colorBlind });
    if (theme !== "system" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = () => applyPrefs({ theme, density, colorBlind });
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [theme, density, colorBlind]);
}

/** App shell (§4): sidebar · [demo banner, top bar, route, status bar] · Copilot drawer. */
export function AppShell({ children }: { children: ReactNode }) {
  useShortcuts();
  usePrefsOnHtml();
  return (
    <TooltipProvider>
      <a
        href="#main"
        className="sr-only z-50 rounded-button bg-accent px-3 py-1.5 text-accent-contrast focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <div className="flex h-dvh overflow-hidden bg-canvas text-primary">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <DemoBanner />
          <TopBar />
          <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto outline-none">
            {children}
          </main>
          <ShellStatusBar />
        </div>
        <CopilotDrawer />
      </div>
      <CommandPalette />
      <ShortcutSheet />
    </TooltipProvider>
  );
}
