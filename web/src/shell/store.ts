// SPDX-License-Identifier: AGPL-3.0-or-later
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export type ThemePref = "dark" | "light" | "system" | "terminal" | "cappuccino" | "mocha";
export type Density = "compact" | "default" | "comfortable";

interface Prefs {
  theme: ThemePref;
  density: Density;
  colorBlind: boolean;
  sidebarCollapsed: boolean;
}

interface ShellState extends Prefs {
  paletteOpen: boolean;
  copilotOpen: boolean;
  shortcutsOpen: boolean;
  mobileNavOpen: boolean;
  setPref: <K extends keyof Prefs>(key: K, value: Prefs[K]) => void;
  setPaletteOpen: (open: boolean) => void;
  setCopilotOpen: (open: boolean) => void;
  setShortcutsOpen: (open: boolean) => void;
  setMobileNavOpen: (open: boolean) => void;
  toggleSidebar: () => void;
}

/** Shell UI state; preferences persist per browser (they are viewing conveniences only). */
export const useShell = create<ShellState>()(
  persist(
    (set) => ({
      theme: "dark",
      density: "default",
      colorBlind: false,
      sidebarCollapsed: false,
      paletteOpen: false,
      copilotOpen: false,
      shortcutsOpen: false,
      mobileNavOpen: false,
      setPref: (key, value) => set({ [key]: value } as Partial<Prefs>),
      setPaletteOpen: (paletteOpen) => set({ paletteOpen }),
      setCopilotOpen: (copilotOpen) => set({ copilotOpen }),
      setShortcutsOpen: (shortcutsOpen) => set({ shortcutsOpen }),
      setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
    }),
    {
      name: "cerno.shell",
      storage: createJSONStorage(() => localStorage),
      partialize: ({ theme, density, colorBlind, sidebarCollapsed }) => ({
        theme,
        density,
        colorBlind,
        sidebarCollapsed,
      }),
    },
  ),
);

/** Resolve "system" and apply theme/density/palette to <html> (tokens key off these). */
export function applyPrefs({
  theme,
  density,
  colorBlind,
}: Pick<Prefs, "theme" | "density" | "colorBlind">) {
  const root = document.documentElement;
  let resolved: string;
  if (theme === "system") {
    resolved = window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
  } else {
    resolved = theme;
  }
  root.dataset.theme = resolved;
  root.dataset.density = density;
  if (colorBlind) root.dataset.palette = "cb";
  else delete root.dataset.palette;
  try {
    // Read by the pre-paint script in index.html.
    localStorage.setItem("cerno.theme", theme);
  } catch {
    /* storage unavailable: preference lasts this session only */
  }
}
