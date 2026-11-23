// SPDX-License-Identifier: AGPL-3.0-or-later
/** Providers table (§5.10): status, capabilities, budget, last error and actions. */
import { AlertTriangle, Check, X } from "lucide-react";
import { Dialog } from "radix-ui";
import { useState } from "react";

import { Button, ProgressBar, ProviderBadge, cn } from "@cerno/ui";

import {
  type ProviderInfo,
  type TestResult,
  useClearProvider,
  useSetProviderEnabled,
  useTestProvider,
} from "../lib/api/use-providers";
import { ProviderRow, connectedLabel, failureLabel } from "../setup/provider-row";
import { formatLimits } from "../setup/presets";
import { capabilityLabel } from "./capabilities";

const HEALTH = {
  healthy: { text: "Healthy", dot: "bg-up" },
  degraded: { text: "Degraded", dot: "bg-warn" },
  rate_limited: { text: "Rate-limited", dot: "bg-warn" },
  off: { text: "Off", dot: "bg-tertiary" },
} as const;

const OFF_REASON: Record<string, string> = {
  missing_config: "No key",
  disabled: "Turned off",
  invalid_config: "Settings invalid",
  unreadable: "Saved key unreadable — enter it again",
};

const WINDOW_TEXT: Record<string, string> = {
  second: "this second",
  minute: "this minute",
  hour: "this hour",
  day: "today",
  month: "this month",
};

/** The window that matters to a person: today's calls, else this month's or this hour's.
 * Per-second/minute limits are pacing, not a budget; they're shown as a rate instead. */
export function headlineBudget(budget: ProviderInfo["budget"]) {
  for (const w of ["day", "month", "hour"]) {
    const found = budget.find((b) => b.window === w);
    if (found) return found;
  }
  return undefined;
}

export function Status({ provider }: { provider: ProviderInfo }) {
  const h = HEALTH[provider.health];
  const reason = provider.health === "off" ? OFF_REASON[provider.state] : undefined;
  return (
    <span className="inline-flex items-center gap-1.5 text-dense">
      <span aria-hidden className={cn("size-2 shrink-0 rounded-full", h.dot)} />
      <span className="font-medium">{h.text}</span>
      {reason && <span className="text-tertiary">· {reason}</span>}
    </span>
  );
}

function Budget({ provider }: { provider: ProviderInfo }) {
  const b = headlineBudget(provider.budget);
  if (!b)
    return (
      <span className="text-dense text-tertiary">
        {provider.budget.length ? `No daily cap · ${formatLimits(provider.rate_limits)}` : "—"}
      </span>
    );
  const ratio = b.limit ? b.used / b.limit : 0;
  const text = `${b.used.toLocaleString("en-US")} / ${b.limit.toLocaleString("en-US")} ${WINDOW_TEXT[b.window] ?? b.window}`;
  return (
    <div className="flex w-36 flex-col gap-1">
      <ProgressBar
        label={`${provider.display_name} calls ${WINDOW_TEXT[b.window] ?? b.window}`}
        value={ratio}
        tone={ratio >= 0.9 ? "error" : "default"}
        valueText={text}
      />
      <span className="text-micro text-secondary tabular-nums">{text}</span>
    </div>
  );
}

const ago = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
function relative(iso: string): string {
  const minutes = Math.round((new Date(iso).getTime() - Date.now()) / 60_000);
  if (Math.abs(minutes) < 60) return ago.format(minutes, "minute");
  const hours = Math.round(minutes / 60);
  return Math.abs(hours) < 48
    ? ago.format(hours, "hour")
    : ago.format(Math.round(hours / 24), "day");
}

function LastError({ provider }: { provider: ProviderInfo }) {
  const e = provider.last_error;
  if (!e) return <span className="text-dense text-tertiary">—</span>;
  return (
    <span className="flex items-start gap-1.5 text-dense">
      <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warn" />
      <span>
        {e.message} <span className="text-tertiary">· {relative(e.at)}</span>
      </span>
    </span>
  );
}

function EditKeyDialog({ provider }: { provider: ProviderInfo }) {
  const managed = provider.fields.length > 0 && provider.fields.every((f) => f.source === "env");
  return (
    <Dialog.Root>
      <Dialog.Trigger asChild>
        <Button
          size="sm"
          variant="ghost"
          disabled={managed}
          title={managed ? "Managed by .env" : undefined}
        >
          {provider.requires_key ? "Edit key" : "Edit"}
        </Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-canvas/70" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed top-1/2 left-1/2 z-50 flex max-h-[90dvh] w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col gap-3 overflow-y-auto rounded-modal border border-subtle bg-elevated p-4 shadow-elevated"
        >
          <div className="flex items-center justify-between">
            <Dialog.Title className="text-section font-semibold">
              {provider.display_name}
            </Dialog.Title>
            <Dialog.Close
              aria-label="Close"
              className="grid size-7 place-items-center rounded-button text-tertiary hover:bg-hover"
            >
              <X aria-hidden className="size-4" />
            </Dialog.Close>
          </div>
          <ProviderRow provider={provider} highlight />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Actions({ provider, align = "end" }: { provider: ProviderInfo; align?: "start" | "end" }) {
  const test = useTestProvider(provider.id);
  const toggle = useSetProviderEnabled(provider.id);
  const clear = useClearProvider(provider.id);
  const [result, setResult] = useState<TestResult | null>(null);
  const [confirmForget, setConfirmForget] = useState(false);
  const saved =
    provider.fields.some((f) => f.source === "saved") || provider.state === "unreadable";
  const error = test.error ?? toggle.error ?? clear.error;
  return (
    <div className={cn("flex flex-col gap-1", align === "end" ? "items-end" : "items-start")}>
      <div className={cn("flex flex-wrap gap-1", align === "end" ? "justify-end" : "-ml-2.5")}>
        <Button
          size="sm"
          variant="ghost"
          disabled={test.isPending || provider.state !== "ready"}
          onClick={() => {
            setResult(null);
            test.mutate({}, { onSuccess: setResult });
          }}
        >
          {test.isPending ? "Testing…" : "Test"}
        </Button>
        <EditKeyDialog provider={provider} />
        {provider.state !== "missing_config" && (
          <Button
            size="sm"
            variant="ghost"
            disabled={toggle.isPending}
            onClick={() => toggle.mutate(!provider.enabled)}
          >
            {provider.enabled ? "Turn off" : "Turn on"}
          </Button>
        )}
        {saved &&
          (confirmForget ? (
            <Button
              size="sm"
              variant="secondary"
              className="text-down"
              onClick={() => clear.mutate(undefined, { onSettled: () => setConfirmForget(false) })}
            >
              Forget saved key?
            </Button>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirmForget(true)}>
              Forget key
            </Button>
          ))}
      </div>
      <p aria-live="polite" className={cn("max-w-72 text-micro", align === "end" && "text-right")}>
        {error ? (
          <span className="text-down">{error.message}</span>
        ) : result?.ok ? (
          <span className="inline-flex items-center gap-1 text-up">
            <Check aria-hidden className="size-3" /> {connectedLabel(provider, result)}
          </span>
        ) : result ? (
          <span className="inline-flex items-center gap-1 text-down">
            <X aria-hidden className="size-3" /> {failureLabel(result.message)}
          </span>
        ) : null}
      </p>
    </div>
  );
}

function Capabilities({ provider }: { provider: ProviderInfo }) {
  const caps = provider.capabilities;
  const shown = caps.slice(0, 4);
  return (
    <ul className="flex max-w-64 flex-wrap gap-1" aria-label="Capabilities">
      {shown.map((c) => (
        <li
          key={c.capability}
          title={c.restricted ? "Not in your plan — skipped for now" : c.capability}
          className={cn(
            "rounded-chip border border-subtle px-1.5 text-micro text-secondary",
            c.restricted && "line-through opacity-60",
          )}
        >
          {capabilityLabel(c.capability)}
        </li>
      ))}
      {caps.length > shown.length && (
        <li
          className="px-1 text-micro text-tertiary"
          title={caps
            .slice(4)
            .map((c) => capabilityLabel(c.capability))
            .join(", ")}
        >
          +{caps.length - shown.length} more
        </li>
      )}
    </ul>
  );
}

function ProviderCard({ provider: p }: { provider: ProviderInfo }) {
  return (
    <li
      aria-label={p.display_name}
      data-provider={p.id}
      className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-3"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <ProviderBadge id={p.id} name={p.display_name} />
        <Status provider={p} />
      </div>
      <Capabilities provider={p} />
      <div className="flex flex-wrap gap-x-6 gap-y-2">
        {p.budget.length > 0 && <Budget provider={p} />}
        {p.last_error && <LastError provider={p} />}
      </div>
      <Actions provider={p} align="start" />
    </li>
  );
}

/** Table from 1280 px; a card per provider below that (no sideways scrolling). */
export function ProviderTable({ providers }: { providers: readonly ProviderInfo[] }) {
  return (
    <>
      <ul className="flex flex-col gap-2 xl:hidden">
        {providers.map((p) => (
          <ProviderCard key={p.id} provider={p} />
        ))}
      </ul>
      <ProviderGrid providers={providers} />
    </>
  );
}

function ProviderGrid({ providers }: { providers: readonly ProviderInfo[] }) {
  return (
    <div className="relative hidden overflow-x-auto rounded-card border border-subtle bg-surface xl:block">
      <table className="w-full min-w-[64rem] border-separate border-spacing-0 text-body">
        <thead>
          <tr className="text-left text-dense text-secondary">
            {["Provider", "Status", "Capabilities", "Budget", "Last error", ""].map((h, i) => (
              <th key={i} scope="col" className="h-row border-b border-subtle px-3 font-medium">
                {h || <span className="sr-only">Actions</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {providers.map((p) => (
            <tr
              key={p.id}
              data-provider={p.id}
              className="align-top [&>*]:border-b [&>*]:border-subtle"
            >
              <th scope="row" className="px-3 py-2.5 text-left font-normal">
                <ProviderBadge id={p.id} name={p.display_name} />
              </th>
              <td className="px-3 py-2.5 whitespace-nowrap">
                <Status provider={p} />
              </td>
              <td className="px-3 py-2.5">
                <Capabilities provider={p} />
              </td>
              <td className="px-3 py-2.5">
                <Budget provider={p} />
              </td>
              <td className="max-w-64 px-3 py-2.5">
                <LastError provider={p} />
              </td>
              <td className="px-3 py-2">
                <Actions provider={p} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
