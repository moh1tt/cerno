// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link } from "@tanstack/react-router";
import { Bell, Menu, Search, Settings, Sparkles } from "lucide-react";
import { Dialog } from "radix-ui";

import { DeltaBadge, Tooltip, Wordmark, cn, formatNumber } from "@cerno/ui";

import { useQuote } from "../lib/live/quotes";

import { modKey } from "./commands";
import { NavList } from "./sidebar";
import { useShell } from "./store";

const ETFS = ["SPY", "QQQ", "IWM"] as const;
/** Not tradable symbols: they need index and FRED data, which arrive with Markets. */
const LATER = ["VIX", "10Y"] as const;

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", {
    timeZone: "America/New_York",
    hour: "numeric",
    minute: "2-digit",
  });
}

function IndexQuote({ symbol }: { symbol: string }) {
  const { quote, isLoading } = useQuote(symbol);
  const pct = quote?.change_pct;
  const tip = quote
    ? `${symbol} ${formatNumber(quote.last, 2)} · ${quote.badge} · ${formatTime(quote.ts)} ET`
    : isLoading
      ? `Loading ${symbol}`
      : `No quote for ${symbol}: add a provider with quotes (Settings › Providers)`;
  return (
    <li className="flex items-baseline gap-1.5 text-dense">
      <Link
        to="/t/$symbol"
        params={{ symbol }}
        className="font-mono font-medium text-secondary hover:text-primary"
      >
        {symbol}
      </Link>
      <Tooltip content={tip}>
        <span tabIndex={0} aria-label={tip}>
          {pct != null ? (
            <DeltaBadge value={pct * 100} digits={2} glyph />
          ) : (
            <span className="tnum text-tertiary">—</span>
          )}
        </span>
      </Tooltip>
    </li>
  );
}

/** Index strip (§4): live ETF quotes from the shared socket. */
function IndexStrip() {
  return (
    <ul aria-label="Market indexes" className="hidden items-center gap-4 xl:flex">
      {ETFS.map((s) => (
        <IndexQuote key={s} symbol={s} />
      ))}
      {LATER.map((s) => (
        <li key={s} className="flex items-baseline gap-1.5 text-dense">
          <span className="font-mono font-medium text-secondary">{s}</span>
          <Tooltip content={`${s} arrives with the Markets page (index and FRED data)`}>
            <span tabIndex={0} className="tnum text-tertiary">
              —
            </span>
          </Tooltip>
        </li>
      ))}
    </ul>
  );
}

function IconButton({
  label,
  hint,
  onClick,
  children,
  pressed,
}: {
  label: string;
  hint?: string;
  onClick?: () => void;
  children: React.ReactNode;
  pressed?: boolean;
}) {
  return (
    <Tooltip content={hint ? `${label} · ${hint}` : label} side="bottom">
      <button
        type="button"
        onClick={onClick}
        aria-label={label}
        aria-pressed={pressed}
        className={cn(
          "grid size-8 place-items-center rounded-button text-secondary hover:bg-hover hover:text-primary",
          pressed && "bg-hover text-primary",
        )}
      >
        {children}
      </button>
    </Tooltip>
  );
}

function MobileNav() {
  const open = useShell((s) => s.mobileNavOpen);
  const setOpen = useShell((s) => s.setMobileNavOpen);
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          type="button"
          aria-label="Open navigation"
          className="grid size-8 place-items-center rounded-button text-secondary hover:bg-hover md:hidden"
        >
          <Menu aria-hidden className="size-4" />
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-canvas/70" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-y-0 left-0 z-50 flex w-64 flex-col gap-3 border-r border-subtle bg-surface p-3"
        >
          <Dialog.Title className="px-1.5 pt-1.5">
            <Wordmark />
          </Dialog.Title>
          <NavList compact={false} onNavigate={() => setOpen(false)} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** Top bar (§4): search, index strip, alerts, Copilot, settings. */
export function TopBar() {
  const openPalette = useShell((s) => s.setPaletteOpen);
  const copilotOpen = useShell((s) => s.copilotOpen);
  const setCopilotOpen = useShell((s) => s.setCopilotOpen);
  const mod = modKey();
  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-subtle bg-surface px-3">
      <MobileNav />
      <button
        type="button"
        onClick={() => openPalette(true)}
        className={cn(
          "flex h-8 w-full max-w-md min-w-0 items-center gap-2 rounded-button border border-subtle bg-canvas px-2.5",
          "text-body text-tertiary hover:border-strong",
        )}
      >
        <Search aria-hidden className="size-4 shrink-0" strokeWidth={1.5} />
        <span className="truncate">Search tickers, screens, commands…</span>
        <kbd className="ml-auto hidden shrink-0 rounded-chip border border-subtle px-1.5 font-mono text-micro sm:inline">
          {mod} K
        </kbd>
      </button>
      <div className="flex-1" />
      <IndexStrip />
      <div className="flex items-center gap-0.5">
        <Tooltip content="Alerts" side="bottom">
          <Link
            to="/alerts"
            aria-label="Alerts"
            className="grid size-8 place-items-center rounded-button text-secondary hover:bg-hover hover:text-primary"
          >
            <Bell aria-hidden className="size-4" strokeWidth={1.5} />
          </Link>
        </Tooltip>
        <IconButton
          label="Copilot"
          hint={`${mod} J`}
          pressed={copilotOpen}
          onClick={() => setCopilotOpen(!copilotOpen)}
        >
          <Sparkles aria-hidden className="size-4" strokeWidth={1.5} />
        </IconButton>
        <Tooltip content="Settings" side="bottom">
          <Link
            to="/settings"
            aria-label="Settings"
            className="grid size-8 place-items-center rounded-button text-secondary hover:bg-hover hover:text-primary"
          >
            <Settings aria-hidden className="size-4" strokeWidth={1.5} />
          </Link>
        </Tooltip>
      </div>
    </header>
  );
}
