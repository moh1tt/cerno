// SPDX-License-Identifier: AGPL-3.0-or-later
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowRight, Lock, X } from "lucide-react";
import { Dialog } from "radix-ui";
import { useEffect, useState } from "react";

import { CapabilityGate, type MarketState, StatusBar, type StreamState, cn } from "@cerno/ui";

import { CopilotChat } from "../copilot/copilot-chat";
import { useCopilotStatus } from "../lib/api/use-copilot";

import { useHealth } from "../lib/api/use-health";
import { type QuoteFeed, useMarketStatus, useQuoteFeed } from "../lib/api/use-market";
import { isFinished, useJobs } from "../lib/api/use-jobs";
import { useProviders } from "../lib/api/use-providers";
import { NAV, SHORTCUTS, modKey } from "./commands";
import { marketState } from "./market-hours";
import { useShell } from "./store";

function Keys({ keys }: { keys: string[] }) {
  const mod = modKey();
  return (
    <span className="flex gap-1">
      {keys.map((k) => (
        <kbd
          key={k}
          className="min-w-6 rounded-chip border border-subtle bg-surface px-1.5 text-center font-mono text-micro text-secondary"
        >
          {k === "⌘" ? mod : k}
        </kbd>
      ))}
    </span>
  );
}

/** `?` sheet listing every shortcut (from the same registry as the palette). */
export function ShortcutSheet() {
  const open = useShell((s) => s.shortcutsOpen);
  const setOpen = useShell((s) => s.setShortcutsOpen);
  const chords = NAV.filter((n) => n.chord);
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-canvas/70" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed top-1/2 left-1/2 z-50 w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-modal border border-subtle bg-elevated p-5 shadow-elevated"
        >
          <div className="mb-4 flex items-center justify-between">
            <Dialog.Title className="text-section font-semibold">Keyboard shortcuts</Dialog.Title>
            <Dialog.Close
              aria-label="Close"
              className="grid size-7 place-items-center rounded-button text-tertiary hover:bg-hover"
            >
              <X aria-hidden className="size-4" />
            </Dialog.Close>
          </div>
          <div className="grid gap-6 sm:grid-cols-2">
            <section>
              <h3 className="mb-2 text-micro font-medium text-tertiary uppercase">General</h3>
              <ul className="flex flex-col gap-2">
                {SHORTCUTS.map((s) => (
                  <li key={s.label} className="flex items-center justify-between gap-3 text-body">
                    {s.label}
                    <Keys keys={s.keys} />
                  </li>
                ))}
              </ul>
            </section>
            <section>
              <h3 className="mb-2 text-micro font-medium text-tertiary uppercase">Go to</h3>
              <ul className="flex flex-col gap-2">
                {chords.map((n) => (
                  <li key={n.to} className="flex items-center justify-between gap-3 text-body">
                    {n.label}
                    <Keys keys={["g", n.chord ?? ""]} />
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** ⌘J Copilot drawer (§5.8, M8). */
export function CopilotDrawer() {
  const open = useShell((s) => s.copilotOpen);
  const setOpen = useShell((s) => s.setCopilotOpen);
  const { data: copilotStatus } = useCopilotStatus();
  const available = copilotStatus?.available ?? false;

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, setOpen]);

  if (!open) return null;

  return (
    <aside
      aria-label="Copilot"
      className="fixed inset-y-0 right-0 z-30 flex w-full flex-col border-l border-subtle bg-surface sm:w-[420px] xl:static xl:z-auto"
    >
      <header className="flex h-12 shrink-0 items-center gap-2 border-b border-subtle px-4">
        <h2 className="text-md font-semibold">Copilot</h2>
        {available && (
          <span className="inline-flex items-center gap-1 rounded-chip border border-subtle px-1.5 text-micro text-secondary">
            <Lock aria-hidden className="size-3" /> Private
          </span>
        )}
        <button
          type="button"
          aria-label="Close Copilot"
          onClick={() => setOpen(false)}
          className="ml-auto grid size-7 place-items-center rounded-button text-tertiary hover:bg-hover hover:text-primary"
        >
          <X aria-hidden className="size-4" />
        </button>
      </header>

      {available ? (
        <CopilotChat />
      ) : (
        <div className="flex flex-1 flex-col justify-center p-4">
          <CapabilityGate
            missing
            capability="llm.chat"
            reason="The research Copilot needs a language model. Ollama runs locally for free; or add a cloud API key in Settings."
            unlockedBy={[
              { id: "ollama", name: "Ollama", note: "local, free" },
              { id: "anthropic", name: "Anthropic", note: "cloud" },
              { id: "openai", name: "OpenAI-compatible", note: "cloud" },
            ]}
          />
        </div>
      )}
    </aside>
  );
}

/** Slim demo banner (§5.11), dismissible for this browser session. */
export function DemoBanner() {
  const { data } = useHealth();
  const [dismissed, setDismissed] = useState(() => {
    try {
      return sessionStorage.getItem("cerno.demoBannerDismissed") === "1";
    } catch {
      return false;
    }
  });

  const isHostedDemo = data?.demo === true;
  const isDemoMode = data?.mode === "demo";

  if ((!isDemoMode && !isHostedDemo) || dismissed) return null;

  const dismiss = () => {
    setDismissed(true);
    try {
      sessionStorage.setItem("cerno.demoBannerDismissed", "1");
    } catch {
      /* ignore */
    }
  };

  return (
    <div
      role="region"
      aria-label="Demo mode"
      className="flex h-8 shrink-0 items-center gap-3 border-b border-subtle bg-accent-tint px-3 text-dense text-primary"
    >
      <span className="rounded-chip bg-accent px-1.5 text-micro font-semibold text-accent-contrast">
        DEMO
      </span>
      <span className="truncate">
        {isHostedDemo ? (
          <>
            <span className="hidden sm:inline">
              Hosted read-only demo — prices are simulated.{" "}
            </span>
            <span className="sm:hidden">Read-only demo. </span>
            <a
              href="https://github.com/moh1tt/cerno"
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-accent hover:underline"
            >
              <span className="hidden sm:inline">Self-host with your own API keys</span>
              <span className="sm:hidden">Self-host</span>
              <ArrowRight aria-hidden className="ml-0.5 inline size-3" />
            </a>
          </>
        ) : (
          <>
            <span className="hidden sm:inline">Demo data — prices are simulated. </span>
            <span className="sm:hidden">Simulated prices. </span>
            <Link
              to="/setup"
              search={{ step: "keys" }}
              className="font-medium text-accent hover:underline"
            >
              <span className="hidden sm:inline">Connect a free provider to go live</span>
              <span className="sm:hidden">Go live</span>
              <ArrowRight aria-hidden className="ml-0.5 inline size-3" />
            </Link>
          </>
        )}
      </span>
      <button
        type="button"
        onClick={dismiss}
        aria-label="Dismiss demo banner"
        className="ml-auto grid size-6 shrink-0 place-items-center rounded-button text-secondary hover:bg-hover"
      >
        <X aria-hidden className="size-3.5" />
      </button>
    </div>
  );
}

function useNow(intervalMs: number): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

/** Bottom status bar (§5.11) fed by the health endpoint and the market clock. */
type QuoteMode = NonNullable<QuoteFeed["mode"]>;
const MARKET_STATES: readonly string[] = ["pre", "open", "post", "closed"];

const FEED_STATE = {
  live: "live",
  delayed: "delayed",
  polling: "polling",
  demo: "demo",
} as const satisfies Record<QuoteMode, StreamState>;

function pollEvery(seconds: number): string {
  return seconds < 120 ? `every ${seconds}s` : `every ${Math.round(seconds / 60)}m`;
}

function closeTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-US", {
    timeZone: "America/New_York",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** Market label from the server calendar; the local clock if the server is unreachable. */
function useMarket(now: Date): { state: MarketState; label?: string } {
  const { data } = useMarketStatus();
  if (!data || !MARKET_STATES.includes(data.state)) return { state: marketState(now) };
  if (data.holiday) return { state: data.state, label: `Market closed · ${data.holiday}` };
  if (data.state === "open" && data.early_close) {
    return { state: "open", label: `Market open · closes ${closeTime(data.closes_at)} ET` };
  }
  return { state: data.state };
}

export function ShellStatusBar() {
  const { data, isError } = useHealth();
  const now = useNow(30_000);
  const market = useMarket(now);
  const feed = useQuoteFeed().data;
  const providers = useProviders().data;
  const providerName = (id: string) => providers?.find((p) => p.id === id)?.display_name ?? id;
  const navigate = useNavigate();
  const jobs = useJobs().data ?? [];
  const running = jobs.filter((j) => j.state === "running").length;
  const queued = jobs.filter((j) => !isFinished(j) && j.state !== "running").length;
  const warnings = [
    ...(isError ? ["Server unreachable"] : []),
    ...(data?.status === "degraded" ? ["Storage degraded — run cerno doctor"] : []),
  ];
  return (
    <StatusBar
      market={market}
      stream={
        feed?.mode && feed.mode in FEED_STATE
          ? {
              state: FEED_STATE[feed.mode],
              ...((feed.provider ?? feed.poll_provider)
                ? { provider: providerName(feed.provider ?? feed.poll_provider ?? "") }
                : {}),
              ...(feed.mode === "polling" && feed.poll_seconds != null
                ? { detail: pollEvery(feed.poll_seconds) }
                : {}),
              symbols: feed.streamed + feed.polled,
            }
          : { state: "off" }
      }
      jobs={{ running, queued, onClick: () => void navigate({ to: "/settings/jobs" }) }}
      warnings={warnings}
      {...(data ? { version: data.version } : {})}
      className={cn("hidden sm:flex")}
    />
  );
}
