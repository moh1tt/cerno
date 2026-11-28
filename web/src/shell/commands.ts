// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * One registry for navigation, the ⌘K palette, keyboard shortcuts and the `?` sheet
 * (design system §4). Add a route or action here and it shows up everywhere.
 */
import {
  Bell,
  BookOpen,
  Briefcase,
  ChartCandlestick,
  Filter,
  FlaskConical,
  House,
  type LucideIcon,
  Network,
  PieChart,
  Settings,
  Star,
} from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Second key of a `g` chord, e.g. "m" for `g m`. */
  chord?: string;
  /** Extra words the palette matches on. */
  keywords?: string[];
}

export const NAV: NavItem[] = [
  { to: "/", label: "Home", icon: House, chord: "h", keywords: ["brief", "today"] },
  {
    to: "/markets",
    label: "Markets",
    icon: ChartCandlestick,
    chord: "m",
    keywords: ["treemap", "movers"],
  },
  { to: "/sectors", label: "Sectors", icon: PieChart, keywords: ["rotation", "rrg"] },
  {
    to: "/screener",
    label: "Screener",
    icon: Filter,
    chord: "s",
    keywords: ["filter", "query", "factors"],
  },
  { to: "/watchlists", label: "Watchlists", icon: Star, chord: "w", keywords: ["lists"] },
  {
    to: "/portfolio",
    label: "Portfolio",
    icon: Briefcase,
    chord: "p",
    keywords: ["holdings", "p&l"],
  },
  {
    to: "/graph",
    label: "Graph Explorer",
    icon: Network,
    chord: "g",
    keywords: ["supply chain", "suppliers", "customers"],
  },
  {
    to: "/backtest",
    label: "Backtester",
    icon: FlaskConical,
    chord: "b",
    keywords: ["ic", "factor", "quantile", "signal"],
  },
  { to: "/research", label: "Research", icon: BookOpen, keywords: ["news", "feed", "notes"] },
  { to: "/alerts", label: "Alerts", icon: Bell, keywords: ["notifications"] },
  { to: "/settings", label: "Settings", icon: Settings, keywords: ["preferences"] },
];

export const SETTINGS_NAV: { to: string; label: string; keywords?: string[] }[] = [
  { to: "/settings/providers", label: "Providers", keywords: ["keys", "api", "data sources"] },
  { to: "/settings/data-health", label: "Data health", keywords: ["freshness"] },
  { to: "/settings/jobs", label: "Jobs", keywords: ["sync", "background"] },
  {
    to: "/settings/appearance",
    label: "Appearance",
    keywords: ["theme", "dark", "light", "density"],
  },
  { to: "/settings/notifications", label: "Notifications" },
  { to: "/settings/plugins", label: "Plugins" },
  { to: "/settings/about", label: "About", keywords: ["version", "license"] },
];

/** Shortcuts that aren't `g` chords; shown in the `?` sheet. */
export const SHORTCUTS: { keys: string[]; label: string }[] = [
  { keys: ["⌘", "K"], label: "Command palette" },
  { keys: ["/"], label: "Search" },
  { keys: ["⌘", "J"], label: "Copilot" },
  { keys: ["⌘", "\\"], label: "Toggle sidebar" },
  { keys: ["?"], label: "Keyboard shortcuts" },
  { keys: ["Esc"], label: "Close panel or dialog" },
  { keys: ["[", "]"], label: "Ticker page: previous / next tab" },
  { keys: ["←", "→"], label: "Chart: scroll back / forward" },
  { keys: ["+", "−"], label: "Chart: zoom in / out" },
  { keys: ["1", "–", "7"], label: "Chart: interval 1m · 5m · 15m · 1h · 1D · 1W · 1M" },
];

/** A plausible ticker the user typed into the palette ("nvda", "BRK.B"). */
export function asTicker(query: string): string | null {
  const t = query.trim().toUpperCase();
  return /^[A-Z]{1,5}([.-][A-Z]{1,2})?$/.test(t) ? t : null;
}

/** Platform label for the modifier key. */
export function modKey(): string {
  return typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform)
    ? "⌘"
    : "Ctrl";
}
