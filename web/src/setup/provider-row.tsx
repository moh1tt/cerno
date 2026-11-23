// SPDX-License-Identifier: AGPL-3.0-or-later
/** One provider in the wizard's "Add keys" step (§5.9 step 2): paste, Test, saved. */
import { AlertTriangle, Check, ExternalLink, Lock, X } from "lucide-react";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";

import { Button, ProviderBadge, cn } from "@cerno/ui";

import {
  type ProviderInfo,
  type TestResult,
  useSaveProvider,
  useTestProvider,
} from "../lib/api/use-providers";
import { UNLOCKS, formatLimits } from "./presets";

type Field = ProviderInfo["fields"][number];

const LABELS: Record<string, string> = {
  api_key: "API key",
  api_key_id: "API key ID",
  api_secret_key: "API secret key",
  user_agent: "Your name and email",
};

const HINTS: Record<string, string> = {
  user_agent: "The SEC asks every app for a contact. It's sent only to sec.gov.",
};

function label(field: Field): string {
  return LABELS[field.name] ?? field.name.replaceAll("_", " ");
}

/** Fields the wizard asks for: secrets and required settings. Options live in Settings. */
export function wizardFields(provider: ProviderInfo): Field[] {
  return provider.fields.filter((f) => f.secret || f.required);
}

function seconds(ms: number | null | undefined): string | null {
  return ms == null ? null : `${(ms / 1000).toFixed(1)} s`;
}

/** "Connected · 60 calls/min · 1.2 s" */
export function connectedLabel(provider: ProviderInfo, result: TestResult): string {
  return [
    result.plan ? `Connected · ${result.plan} plan` : "Connected",
    formatLimits(provider.rate_limits),
    seconds(result.latency_ms),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** Plain-language text for a failed test; vendor messages pass through unchanged. */
export function failureLabel(message: string): string {
  if (/401|403|unauthori[sz]ed|invalid api key|rejected/i.test(message) && !/check/i.test(message))
    return `${message} — check you copied the whole key`;
  return message || "The test failed";
}

function Status({ provider, result }: { provider: ProviderInfo; result: TestResult | null }) {
  const icon = "size-3.5 shrink-0";
  if (result && !result.ok)
    return (
      <span className="flex items-start gap-1.5 text-down">
        <X aria-hidden className={cn(icon, "mt-0.5")} />
        <span>{failureLabel(result.message)}</span>
      </span>
    );
  if (result?.ok)
    return (
      <span className="flex items-center gap-1.5 text-up">
        <Check aria-hidden className={icon} />
        {connectedLabel(provider, result)}
      </span>
    );
  if (provider.state === "unreadable")
    return (
      <span className="flex items-center gap-1.5 text-warn">
        <AlertTriangle aria-hidden className={icon} />
        The saved key can't be read on this machine — enter it again.
      </span>
    );
  if (provider.state === "ready" && provider.requires_key)
    return (
      <span className="flex items-center gap-1.5 text-secondary">
        <Check aria-hidden className={icon} />
        Key set · {formatLimits(provider.rate_limits)}
      </span>
    );
  return <span className="text-tertiary">{formatLimits(provider.rate_limits)}</span>;
}

export interface ProviderRowProps {
  provider: ProviderInfo;
  /** Deep-linked from a capability gate: scroll into view and focus the first field. */
  highlight?: boolean;
}

export function ProviderRow({ provider, highlight = false }: ProviderRowProps) {
  const id = useId();
  const fields = wizardFields(provider);
  const editable = fields.filter((f) => f.source !== "env");
  const managed = fields.length > 0 && editable.length === 0;
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<TestResult | null>(provider.last_test ?? null);
  const test = useTestProvider(provider.id);
  const save = useSaveProvider(provider.id);
  const rowRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!highlight || !rowRef.current) return;
    rowRef.current.scrollIntoView?.({ block: "center" });
    rowRef.current.querySelector<HTMLInputElement>("input:not([readonly])")?.focus();
  }, [highlight]);

  const typed = Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim()));
  const busy = test.isPending || save.isPending;
  const error = test.error ?? save.error;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setResult(null);
    try {
      const outcome = await test.mutateAsync(typed);
      setResult(outcome);
      // A passing test with new values saves them: "Connected" means it stays connected.
      if (outcome.ok && Object.keys(typed).length) {
        await save.mutateAsync(typed);
        setValues({});
      }
    } catch {
      /* shown via `error` */
    }
  };

  return (
    <article
      ref={rowRef}
      aria-labelledby={`${id}-name`}
      data-provider-row={provider.id}
      className={cn(
        "flex flex-col gap-3 rounded-card border bg-surface p-4",
        highlight ? "border-accent" : "border-subtle",
      )}
    >
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <h3 id={`${id}-name`} className="text-md">
            <ProviderBadge id={provider.id} name={provider.display_name} />
          </h3>
          <p className="text-body text-secondary">
            {UNLOCKS[provider.id] ?? provider.capabilities.map((c) => c.capability).join(", ")}
          </p>
        </div>
        {managed ? (
          <span className="inline-flex items-center gap-1 rounded-chip border border-subtle px-1.5 text-micro text-secondary">
            <Lock aria-hidden className="size-3" /> Managed by .env
          </span>
        ) : (
          provider.signup_url && (
            <a
              href={provider.signup_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-body font-medium text-accent hover:underline"
            >
              {provider.requires_key ? "Get free key" : "Learn more"}
              <ExternalLink aria-hidden className="size-3.5" />
              <span className="sr-only">(opens in a new tab)</span>
            </a>
          )
        )}
      </div>

      <form onSubmit={(e) => void onSubmit(e)} className="flex flex-col gap-2">
        {fields.map((f) => (
          <label key={f.name} className="flex flex-col gap-1">
            <span className="text-dense text-secondary">{label(f)}</span>
            <input
              name={f.name}
              type={f.secret ? "password" : "text"}
              autoComplete="off"
              spellCheck={false}
              readOnly={f.source === "env"}
              value={f.source === "env" && !f.secret ? (f.value ?? "") : (values[f.name] ?? "")}
              placeholder={
                f.source === "env"
                  ? "Managed by .env"
                  : f.source === "saved"
                    ? f.secret
                      ? "Saved — paste to replace"
                      : (f.value ?? "Saved")
                    : f.name === "user_agent"
                      ? "Jane Doe jane@example.com"
                      : "Paste here"
              }
              onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
              className={cn(
                "h-8 rounded-button border border-strong bg-canvas px-2.5 font-mono text-body text-primary",
                "placeholder:font-sans placeholder:text-tertiary read-only:opacity-70",
                "focus-visible:border-accent focus-visible:outline-none",
              )}
            />
            {HINTS[f.name] && <span className="text-micro text-tertiary">{HINTS[f.name]}</span>}
          </label>
        ))}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" size="sm" disabled={busy}>
            {test.isPending ? "Testing…" : save.isPending ? "Saving…" : "Test"}
          </Button>
          <p aria-live="polite" className="min-w-0 flex-1 text-dense">
            {error ? (
              <span className="flex items-center gap-1.5 text-down">
                <X aria-hidden className="size-3.5 shrink-0" />
                {error.message}
              </span>
            ) : (
              !busy && <Status provider={provider} result={result} />
            )}
          </p>
        </div>
      </form>
    </article>
  );
}
