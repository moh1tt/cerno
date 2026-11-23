// SPDX-License-Identifier: AGPL-3.0-or-later
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { Command, defaultFilter } from "cmdk";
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
import { useEffect, useRef, useState } from "react";

import { DeltaBadge, Monogram, cn, formatNumber } from "@cerno/ui";

import { type SearchHit, useDebounced, useSecuritySearch } from "../lib/api/use-search";
import { prefetchBars } from "../lib/live/bars";
import { useQuote, useQuoteBatch, useQuoteStore } from "../lib/live/quotes";
import { NAV, SETTINGS_NAV, asTicker } from "./commands";
import { type Recent, useRecents } from "./recents";
import { applyPrefs, useShell } from "./store";

const SECURITY = "security:";
const MIN_SCORE = 0.2;
const ITEM = cn(
  "flex h-9 cursor-pointer items-center gap-2.5 rounded-button px-2.5 text-body text-secondary",
  "data-[selected=true]:bg-hover data-[selected=true]:text-primary",
);
const GROUP =
  "[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-micro [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-tertiary";

interface Action {
  value: string;
  label: string;
  icon: LucideIcon;
  keywords?: string[];
  hint?: string;
  run: () => void;
}

function Item({
  value,
  icon: Icon,
  onSelect,
  children,
  hint,
}: {
  value: string;
  icon: LucideIcon;
  onSelect: () => void;
  children: React.ReactNode;
  hint?: string | undefined;
}) {
  return (
    <Command.Item value={value} onSelect={onSelect} className={ITEM}>
      <Icon aria-hidden className="size-4 shrink-0" strokeWidth={1.5} />
      <span className="truncate">{children}</span>
      {hint && <kbd className="ml-auto font-mono text-micro text-tertiary">{hint}</kbd>}
    </Command.Item>
  );
}

/** Last price and day change once known (seeded in one batch; the highlighted row streams). */
function MiniQuote({ symbol }: { symbol: string }) {
  const quote = useQuoteStore((s) => s.quotes[symbol]);
  if (!quote) return null;
  return (
    <span className="ml-auto flex shrink-0 items-baseline gap-2 text-dense" title={quote.badge}>
      <span className="tnum text-primary">{formatNumber(quote.last, 2)}</span>
      {quote.change_pct != null && <DeltaBadge value={quote.change_pct * 100} digits={2} />}
    </span>
  );
}

type Security = Pick<SearchHit, "symbol" | "name"> &
  Partial<Pick<SearchHit, "note" | "active" | "exchange">>;

function SecurityItem({ security, onSelect }: { security: Security; onSelect: () => void }) {
  const { symbol, name, note, active = true } = security;
  return (
    <Command.Item value={`${SECURITY}${symbol}`} onSelect={onSelect} className={ITEM}>
      <Monogram id={symbol} label={name || symbol} />
      <span className="w-16 shrink-0 truncate font-mono font-medium text-primary">{symbol}</span>
      <span className="min-w-0 truncate">{name}</span>
      {note && <span className="shrink-0 text-dense text-tertiary">· {note}</span>}
      {!active && (
        <span className="shrink-0 rounded-chip border border-subtle px-1.5 text-micro text-tertiary">
          Delisted
        </span>
      )}
      <MiniQuote symbol={symbol} />
    </Command.Item>
  );
}

/** Stored tickers use SEC's dash for share classes (`BRK-B`). */
const toSymbol = (ticker: string) => ticker.replace(/[./]/g, "-");

/** ⌘K palette (§3 CommandPalette): securities, recents, screens, settings and actions. */
export function CommandPalette() {
  const open = useShell((s) => s.paletteOpen);
  const setOpen = useShell((s) => s.setPaletteOpen);
  const navigate = useNavigate();
  const client = useQueryClient();
  const recents = useRecents((s) => s.recents);
  const addRecent = useRecents((s) => s.add);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState("");
  const q = query.trim();
  const search = useSecuritySearch(open ? query : "");
  const ticker = asTicker(query);
  const tickerSymbol = ticker ? toSymbol(ticker) : null;
  // A ticker Cerno doesn't list yet can still be opened ("apple" finds Apple instead).
  const offerTicker = tickerSymbol && !search.pending && search.hits.length === 0;

  const securities: Security[] = q
    ? search.hits
    : recents.map((r: Recent) => ({ ...r, name: r.name ?? "" }));
  useQuoteBatch(open ? securities.slice(0, 8).map((s) => s.symbol) : []);

  // The highlighted security streams, and its chart data is warmed after a short dwell.
  const activeSymbol = active.startsWith(SECURITY) ? active.slice(SECURITY.length) : undefined;
  useQuote(open ? activeSymbol : undefined);
  const dwelt = useDebounced(activeSymbol, 150);
  // Charts serve stored listings, so warm them only once the universe is synced.
  const stored = search.meta?.provider === "local";
  useEffect(() => {
    if (open && dwelt && stored) void prefetchBars(client, dwelt, "1d").catch(() => undefined);
  }, [open, dwelt, stored, client]);

  const run = (fn: () => void) => {
    setOpen(false);
    setQuery("");
    fn();
  };
  const go = (to: string, params?: Record<string, string>) =>
    run(() => void navigate({ to, ...(params ? { params } : {}) }));
  const openSecurity = (s: Recent) =>
    run(() => {
      addRecent(s);
      void navigate({ to: "/t/$symbol", params: { symbol: s.symbol } });
    });
  const cycleTheme = () =>
    run(() => {
      const s = useShell.getState();
      const theme = s.theme === "dark" ? "light" : s.theme === "light" ? "system" : "dark";
      s.setPref("theme", theme);
      applyPrefs({ ...s, theme });
    });

  const actions: Action[] = [
    {
      value: "Ask Copilot",
      label: "Ask Copilot…",
      icon: Sparkles,
      hint: "⌘ J",
      run: () => run(() => useShell.getState().setCopilotOpen(true)),
    },
    {
      value: "Change theme",
      label: "Change theme (dark → light → system)",
      icon: Contrast,
      keywords: ["dark", "light", "system"],
      run: cycleTheme,
    },
    {
      value: "Toggle sidebar",
      label: "Toggle sidebar",
      icon: PanelLeft,
      hint: "⌘ \\",
      run: () => run(() => useShell.getState().toggleSidebar()),
    },
    {
      value: "Keyboard shortcuts",
      label: "Keyboard shortcuts",
      icon: Keyboard,
      hint: "?",
      run: () => run(() => useShell.getState().setShortcutsOpen(true)),
    },
    {
      value: "Connect data provider",
      label: "Connect a data provider",
      icon: ArrowRight,
      keywords: ["keys", "api", "live", "setup", "wizard"],
      run: () => go("/setup"),
    },
  ];

  // Securities come ranked from the server; the rest is filtered here like cmdk would.
  // cmdk's fuzzy score: real matches score ~0.9, scattered letters ("apple" in "Graph
  // Explorer") under 0.2.
  const matches = (value: string, keywords?: string[]) =>
    !q || defaultFilter(value, q, keywords) > MIN_SCORE;
  const nav = NAV.filter((n) => matches(n.label, n.keywords));
  const settings = SETTINGS_NAV.filter((n) => matches(`Settings ${n.label}`, n.keywords));
  const acts = actions.filter((a) => matches(a.value, a.keywords));

  // Results arrive after typing: highlight the best one rather than a stale row.
  const first = securities[0]
    ? `${SECURITY}${securities[0].symbol}`
    : offerTicker
      ? `ticker ${tickerSymbol}`
      : (nav[0]?.label ?? (settings[0] ? `Settings ${settings[0].label}` : (acts[0]?.value ?? "")));
  // cmdk picks its highlight when rows mount; set ours on the next frame, after it has.
  useEffect(() => {
    const frame = requestAnimationFrame(() => setActive(first));
    return () => cancelAnimationFrame(frame);
  }, [first]);

  // Enter pressed before results arrive ("aapl⏎" typed fast) runs once they're in.
  const enterQueued = useRef(false);
  const handlerFor = (value: string): (() => void) | undefined => {
    const security = securities.find((x) => `${SECURITY}${x.symbol}` === value);
    if (security) return () => openSecurity({ symbol: security.symbol, name: security.name });
    if (tickerSymbol && value === `ticker ${tickerSymbol}`)
      return () => openSecurity({ symbol: tickerSymbol });
    const page = [...nav, ...settings.map((n) => ({ ...n, label: `Settings ${n.label}` }))].find(
      (n) => n.label === value,
    );
    if (page) return () => go(page.to);
    return acts.find((x) => x.value === value)?.run;
  };
  useEffect(() => {
    if (!enterQueued.current || search.pending) return;
    enterQueued.current = false;
    handlerFor(first)?.();
  });

  return (
    <Command.Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) setQuery("");
      }}
      label="Command palette"
      shouldFilter={false}
      value={active}
      onValueChange={setActive}
      overlayClassName="fixed inset-0 z-40 bg-canvas/70"
      contentClassName={cn(
        "fixed top-[12vh] left-1/2 z-50 w-[min(640px,calc(100vw-2rem))] -translate-x-1/2",
        "overflow-hidden rounded-modal border border-subtle bg-elevated shadow-elevated",
      )}
    >
      <Command.Input
        onKeyDown={(e) => {
          if (e.key === "Enter" && q && search.pending) {
            e.preventDefault(); // cmdk would act on a stale row
            enterQueued.current = true;
          }
        }}
        value={query}
        onValueChange={setQuery}
        placeholder="Search tickers, screens, commands…"
        className="h-12 w-full border-b border-subtle bg-transparent px-4 text-md text-primary outline-none placeholder:text-tertiary"
      />
      <Command.List className="max-h-[min(420px,60vh)] overflow-y-auto p-1.5">
        {q && search.pending && search.hits.length === 0 && (
          <Command.Loading className="px-3 py-2 text-dense text-tertiary">
            Searching…
          </Command.Loading>
        )}
        {!search.pending && (
          <Command.Empty className="px-3 py-6 text-center text-body text-tertiary">
            No matches. Try a ticker like NVDA or a company name.
          </Command.Empty>
        )}
        {search.meta?.missing_capabilities?.length ? (
          <p className="px-3 py-2 text-dense text-tertiary">
            Ticker search needs a reference provider: SEC EDGAR is free (Settings › Providers).
          </p>
        ) : null}
        {securities.length > 0 && (
          <Command.Group heading={q ? "Securities" : "Recent"} className={GROUP}>
            {securities.map((s) => (
              <SecurityItem
                key={s.symbol}
                security={s}
                onSelect={() => openSecurity({ symbol: s.symbol, name: s.name })}
              />
            ))}
          </Command.Group>
        )}
        {offerTicker && tickerSymbol && (
          <Command.Group heading="Ticker" className={GROUP}>
            <Item
              value={`ticker ${tickerSymbol}`}
              icon={TrendingUp}
              onSelect={() => openSecurity({ symbol: tickerSymbol })}
            >
              Open {tickerSymbol}
            </Item>
          </Command.Group>
        )}
        {nav.length > 0 && (
          <Command.Group heading="Go to" className={GROUP}>
            {nav.map((n) => (
              <Item
                key={n.to}
                value={n.label}
                icon={n.icon}
                onSelect={() => go(n.to)}
                hint={n.chord ? `g ${n.chord}` : undefined}
              >
                {n.label}
              </Item>
            ))}
          </Command.Group>
        )}
        {settings.length > 0 && (
          <Command.Group heading="Settings" className={GROUP}>
            {settings.map((n) => (
              <Item
                key={n.to}
                value={`Settings ${n.label}`}
                icon={Settings2}
                onSelect={() => go(n.to)}
              >
                Settings › {n.label}
              </Item>
            ))}
          </Command.Group>
        )}
        {acts.length > 0 && (
          <Command.Group heading="Actions" className={GROUP}>
            {acts.map((a) => (
              <Item key={a.value} value={a.value} icon={a.icon} hint={a.hint} onSelect={a.run}>
                {a.label}
              </Item>
            ))}
          </Command.Group>
        )}
      </Command.List>
    </Command.Dialog>
  );
}
