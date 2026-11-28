// SPDX-License-Identifier: AGPL-3.0-or-later
/** Connect-data stepper (§5.9): preset → keys → what to track → start. Skippable throughout. */
import { Link, useNavigate } from "@tanstack/react-router";
import { Check, FileUp, Minus } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";

import { Button, ErrorState, Loading, ProviderBadge, Skeleton, Wordmark, cn } from "@cerno/ui";

import {
  type Onboarding,
  useOnboarding,
  useProviders,
  useUpdateOnboarding,
} from "../lib/api/use-providers";
import { BootstrapRow } from "../jobs/job-progress";
import { useHealth } from "../lib/api/use-health";
import { formatEta, useBootstrap, useStartBootstrap } from "../lib/api/use-jobs";
import {
  FEATURES,
  PRESETS,
  type Preset,
  type PresetId,
  UPCOMING_NAMES,
  presetById,
  presetProviders,
  signupLabel,
  signupsNeeded,
} from "./presets";
import { ProviderRow } from "./provider-row";
import { parseTickers } from "./tickers";
import { useWatchlistStore } from "../watchlists/store";

export const STEPS = [
  { id: "preset", label: "Choose a preset" },
  { id: "keys", label: "Add keys" },
  { id: "track", label: "Pick what to track" },
  { id: "start", label: "First sync" },
] as const;
export type StepId = (typeof STEPS)[number]["id"];

export interface WizardSearch {
  step?: StepId;
  /** Provider row to scroll to and focus (deep link from a capability gate). */
  provider?: string;
  preset?: PresetId;
}

function Stepper({ current }: { current: StepId }) {
  const index = STEPS.findIndex((s) => s.id === current);
  return (
    <ol aria-label="Setup steps" className="flex flex-wrap gap-x-5 gap-y-2">
      {STEPS.map((s, i) => (
        <li
          key={s.id}
          aria-current={i === index ? "step" : undefined}
          className={cn(
            "flex items-center gap-2 text-dense",
            i === index ? "font-medium text-primary" : "text-tertiary",
          )}
        >
          <span
            aria-hidden
            className={cn(
              "grid size-5 place-items-center rounded-full border text-micro tabular-nums",
              i < index && "border-accent bg-accent text-accent-contrast",
              i === index && "border-accent text-accent",
              i > index && "border-strong",
            )}
          >
            {i < index ? <Check className="size-3" /> : i + 1}
          </span>
          <span className={cn(i !== index && "hidden sm:inline")}>{s.label}</span>
          {i < index && <span className="sr-only">(done)</span>}
        </li>
      ))}
    </ol>
  );
}

function Footer({
  onBack,
  onSkip,
  next,
}: {
  onBack?: () => void;
  onSkip?: () => void;
  next: ReactNode;
}) {
  return (
    <div className="flex items-center gap-3 border-t border-subtle pt-4">
      {onBack && (
        <Button variant="ghost" onClick={onBack}>
          Back
        </Button>
      )}
      <div className="ml-auto flex gap-3">
        {onSkip && (
          <Button variant="ghost" onClick={onSkip}>
            Skip
          </Button>
        )}
        {next}
      </div>
    </div>
  );
}

function PresetCard({
  preset,
  selected,
  signups,
  onSelect,
}: {
  preset: Preset;
  selected: boolean;
  signups: string;
  onSelect: () => void;
}) {
  return (
    <label
      className={cn(
        "relative flex cursor-pointer flex-col gap-3 rounded-card border bg-surface p-4",
        "has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
        selected ? "border-accent" : "border-subtle hover:border-strong",
      )}
    >
      <input
        type="radio"
        name="preset"
        value={preset.id}
        checked={selected}
        onChange={onSelect}
        className="sr-only"
      />
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-section font-semibold whitespace-nowrap">{preset.name}</span>
        {preset.recommended && (
          <span className="rounded-chip bg-accent-tint px-1.5 text-micro font-medium text-accent">
            Recommended
          </span>
        )}
      </span>
      <span className="text-body text-secondary">{preset.blurb}</span>
      <ul className="flex flex-col gap-1 text-dense">
        {FEATURES.map((f) => {
          const has = preset.features.includes(f);
          return (
            <li key={f} className={cn("flex items-center gap-1.5", !has && "text-tertiary")}>
              {has ? (
                <Check aria-hidden className="size-3.5 text-up" />
              ) : (
                <Minus aria-hidden className="size-3.5" />
              )}
              {f}
              <span className="sr-only">{has ? "(included)" : "(not included)"}</span>
            </li>
          );
        })}
      </ul>
      <span className="mt-auto text-dense text-tertiary tabular-nums">{signups}</span>
    </label>
  );
}

function ProvidersGate({ children }: { children: (p: ProviderInfoList) => ReactNode }) {
  const providers = useProviders();
  if (providers.isPending)
    return (
      <Loading label="Loading providers">
        <div className="flex flex-col gap-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32 w-full rounded-card" />
          ))}
        </div>
      </Loading>
    );
  if (providers.isError || !providers.data)
    return (
      <ErrorState
        detail="Couldn't reach the Cerno server. Is it still running?"
        onRetry={() => void providers.refetch()}
      />
    );
  return <>{children(providers.data)}</>;
}
type ProviderInfoList = NonNullable<ReturnType<typeof useProviders>["data"]>;

function PresetStep({ preset, onPick }: { preset: Preset; onPick: (id: PresetId) => void }) {
  const providers = useProviders();
  return (
    <fieldset className="grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <legend className="sr-only">Preset</legend>
      {PRESETS.map((p) => (
        <PresetCard
          key={p.id}
          preset={p}
          selected={p.id === preset.id}
          signups={
            providers.data ? signupLabel(signupsNeeded(p, providers.data), p.id === "paid") : " "
          }
          onSelect={() => onPick(p.id)}
        />
      ))}
    </fieldset>
  );
}

function KeysStep({ preset, focus }: { preset: Preset; focus: string | undefined }) {
  return (
    <ProvidersGate>
      {(all) => {
        const { rows, unavailable } = presetProviders(preset, all);
        // A deep-linked provider outside the preset still gets its row, first.
        const linked =
          focus && !rows.some((r) => r.id === focus) && all.find((p) => p.id === focus);
        const list = linked ? [linked, ...rows] : rows;
        return (
          <div className="flex flex-col gap-3">
            {list
              .filter((p) => p.id !== "demo")
              .map((p) => (
                <ProviderRow key={p.id} provider={p} highlight={p.id === focus} />
              ))}
            {unavailable.length > 0 && (
              <p className="text-dense text-tertiary">
                Coming in a later release:{" "}
                {unavailable.map((id) => UPCOMING_NAMES[id] ?? id).join(", ")}.
              </p>
            )}
            <p className="text-dense text-tertiary">
              Keys are encrypted on this computer and only ever sent to the provider they belong to.
              Keys in <code className="font-mono">.env</code> always take precedence.
            </p>
          </div>
        );
      }}
    </ProvidersGate>
  );
}

export interface TrackSelection {
  lists: string[];
  tickers: string[];
}

function TrackStep({
  state,
  selection,
  onChange,
}: {
  state: Onboarding;
  selection: TrackSelection;
  onChange: (s: TrackSelection) => void;
}) {
  const id = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const [text, setText] = useState(selection.tickers.join(", "));
  const [rejected, setRejected] = useState<string[]>([]);
  const apply = (raw: string) => {
    const parsed = parseTickers(raw);
    setRejected(parsed.rejected);
    onChange({ ...selection, tickers: parsed.tickers });
  };
  const toggle = (listId: string) =>
    onChange({
      ...selection,
      lists: selection.lists.includes(listId)
        ? selection.lists.filter((l) => l !== listId)
        : [...selection.lists, listId],
    });
  const onFile = async (file: File | undefined) => {
    if (!file) return;
    const content = await file.text();
    const merged = [...selection.tickers, ...parseTickers(content).tickers].join(", ");
    setText(merged);
    apply(merged);
  };
  return (
    <div className="flex flex-col gap-5">
      <fieldset className="grid min-w-0 gap-3 sm:grid-cols-2">
        <legend className="mb-2 text-md font-medium">Starter lists</legend>
        {state.available_lists.map((l) => {
          const on = selection.lists.includes(l.id);
          return (
            <label
              key={l.id}
              className={cn(
                "flex min-w-0 cursor-pointer gap-3 rounded-card border bg-surface p-4",
                "has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
                on ? "border-accent" : "border-subtle hover:border-strong",
              )}
            >
              <input
                type="checkbox"
                checked={on}
                onChange={() => toggle(l.id)}
                className="mt-0.5 size-4 accent-(--accent)"
              />
              <span className="flex min-w-0 flex-col gap-1">
                <span className="text-md font-medium">{l.name}</span>
                <span className="text-dense text-secondary">{l.description}</span>
                <span className="truncate font-mono text-micro text-tertiary">
                  {l.tickers.join(" ")}
                </span>
              </span>
            </label>
          );
        })}
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          className="flex gap-3 rounded-card border border-dashed border-strong bg-surface p-4 text-left hover:bg-hover"
        >
          <FileUp aria-hidden className="mt-0.5 size-4 text-accent" />
          <span className="flex flex-col gap-1">
            <span className="text-md font-medium">Your portfolio CSV</span>
            <span className="text-dense text-secondary">
              A broker export with a Symbol or Ticker column. Read in your browser; only the tickers
              are kept.
            </span>
          </span>
        </button>
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv,text/plain"
          aria-label="Portfolio CSV file"
          className="hidden"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
      </fieldset>
      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${id}-paste`} className="text-md font-medium">
          Or paste tickers
        </label>
        <textarea
          id={`${id}-paste`}
          value={text}
          rows={3}
          spellCheck={false}
          placeholder="AAPL, MSFT, NVDA"
          onChange={(e) => setText(e.target.value)}
          onBlur={() => apply(text)}
          className="rounded-button border border-strong bg-canvas p-2.5 font-mono text-body text-primary placeholder:text-tertiary focus-visible:border-accent focus-visible:outline-none"
        />
        <p aria-live="polite" className="text-dense text-tertiary tabular-nums">
          {selection.tickers.length > 0 && `${selection.tickers.length} tickers`}
          {rejected.length > 0 && (
            <span className="text-warn"> · Skipped: {rejected.slice(0, 8).join(", ")}</span>
          )}
        </p>
      </div>
    </div>
  );
}

function StartStep({ selection }: { selection: TrackSelection }) {
  const providers = useProviders();
  const health = useHealth();
  const plan = useBootstrap();
  const start = useStartBootstrap();
  const started = useRef(false);
  // Kick off the first sync once when this step opens; the app is usable meanwhile.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    start.mutate();
  }, [start]);
  const connected = (providers.data ?? []).filter((p) => p.state === "ready" && p.id !== "demo");
  const demo = health.data?.mode !== "live";
  const items = plan.data ?? start.data; // the query cache is what live updates patch
  const etas = (items ?? []).flatMap((i) =>
    i.job?.state === "running" && i.job.eta_seconds != null ? [i.job.eta_seconds] : [],
  );
  const eta = formatEta(etas.length ? Math.max(...etas) : null);
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <p className="text-md">
        {demo
          ? "You're set up with demo prices and real SEC data. Add a key any time from Settings → Providers."
          : "You're connected. Cerno fills in data in the background — start exploring now."}
        {eta && <span className="text-secondary"> About {eta} to go.</span>}
      </p>
      <section
        aria-label="First sync"
        className="rounded-card border border-subtle bg-surface px-4 py-1.5"
      >
        {items ? (
          <ul className="divide-y divide-(--border-subtle)">
            {items.map((item) => (
              <BootstrapRow key={item.dataset} item={item} demo={demo} />
            ))}
          </ul>
        ) : plan.isError && start.isError ? (
          <ErrorState
            detail="Couldn't reach the Cerno server."
            onRetry={() => start.mutate()}
            className="py-6"
          />
        ) : (
          <Loading label="Loading the sync plan">
            <div className="flex flex-col gap-4 py-3">
              {Array.from({ length: 6 }, (_, i) => (
                <Skeleton key={i} className="h-4 w-full" />
              ))}
            </div>
          </Loading>
        )}
      </section>
      <ul className="flex flex-wrap items-center gap-x-4 gap-y-2 text-body text-secondary">
        {connected.map((p) => (
          <li key={p.id} className="flex items-center gap-1.5">
            <Check aria-hidden className="size-3.5 text-up" />
            <ProviderBadge id={p.id} name={p.display_name} />
          </li>
        ))}
        <li className="tabular-nums">
          {selection.lists.length} starter list{selection.lists.length === 1 ? "" : "s"} ·{" "}
          {selection.tickers.length} imported ticker{selection.tickers.length === 1 ? "" : "s"}
          <span className="text-tertiary"> — added to Watchlists on finish.</span>
        </li>
      </ul>
    </div>
  );
}

const HEADINGS: Record<StepId, { title: string; description: string }> = {
  preset: {
    title: "Choose a preset",
    description:
      "Every key is optional and free tiers come first. You can change all of this later in Settings.",
  },
  keys: {
    title: "Add keys",
    description:
      "Sign up, paste the key and press Test. Each provider's free limits are shown so nothing surprises you.",
  },
  track: {
    title: "Pick what to track",
    description:
      "Start from a list or bring your own tickers. These are lists, not recommendations.",
  },
  start: {
    title: "Getting your data",
    description:
      "Cerno is filling in data in the background. You don't need to wait — progress also shows in Settings → Jobs.",
  },
};

export function Wizard({ search }: { search: WizardSearch }) {
  const navigate = useNavigate();
  const onboarding = useOnboarding();
  const update = useUpdateOnboarding();
  const seedWatchlists = useWatchlistStore((s) => s.seedFromOnboarding);
  const step: StepId = search.step ?? "preset";
  const preset = presetById(search.preset ?? onboarding.data?.preset ?? undefined);
  const [selection, setSelection] = useState<TrackSelection | null>(null);
  const current = selection ?? {
    lists: onboarding.data?.starter_lists ?? [],
    tickers: onboarding.data?.tickers ?? [],
  };

  const go = (next: StepId, extra: Partial<WizardSearch> = {}) =>
    void navigate({ to: "/setup", search: { step: next, preset: preset.id, ...extra } });
  const finish = async () => {
    try {
      const state = await update.mutateAsync({ status: "done" });
      // Seed local watchlists from chosen starter lists (idempotent)
      const availableLists = onboarding.data?.available_lists ?? [];
      const chosenIds = new Set(state.starter_lists ?? []);
      seedWatchlists(
        availableLists.filter((l) => chosenIds.has(l.id)),
        state.tickers ?? [],
      );
    } finally {
      void navigate({ to: "/" });
    }
  };
  const saveTrack = async () => {
    try {
      await update.mutateAsync({ starter_lists: current.lists, tickers: current.tickers });
      go("start");
    } catch {
      /* shown via update.error */
    }
  };
  const index = STEPS.findIndex((s) => s.id === step);
  const back = index > 0 ? () => go(STEPS[index - 1]?.id ?? "preset") : undefined;
  const heading = HEADINGS[step];

  return (
    <div className="flex min-h-dvh flex-col bg-canvas text-primary">
      <header className="flex h-12 shrink-0 items-center gap-4 border-b border-subtle px-4">
        <Wordmark />
        <Link to="/" className="ml-auto text-body text-secondary hover:text-primary">
          Exit setup
        </Link>
      </header>
      <main id="main" className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-6 p-4 md:p-8">
        <Stepper current={step} />
        <div className="flex flex-col gap-1">
          <h1 className="text-panel font-semibold">{heading.title}</h1>
          <p className="max-w-2xl text-body text-secondary">{heading.description}</p>
        </div>
        {step === "preset" && (
          <PresetStep preset={preset} onPick={(id) => go("preset", { preset: id })} />
        )}
        {step === "keys" && <KeysStep preset={preset} focus={search.provider} />}
        {step === "track" &&
          (onboarding.data ? (
            <TrackStep state={onboarding.data} selection={current} onChange={setSelection} />
          ) : onboarding.isError ? (
            <ErrorState
              detail="Couldn't reach the Cerno server."
              onRetry={() => void onboarding.refetch()}
            />
          ) : (
            <Skeleton className="h-64 w-full rounded-card" />
          ))}
        {step === "start" && <StartStep selection={current} />}
        {update.error && (
          <p role="alert" className="text-dense text-down">
            {update.error.message}
          </p>
        )}
        <Footer
          {...(back ? { onBack: back } : {})}
          {...(step !== "start" ? { onSkip: () => go(STEPS[index + 1]?.id ?? "start") } : {})}
          next={
            step === "preset" ? (
              <Button
                variant="primary"
                onClick={() => {
                  update.mutate({ preset: preset.id });
                  go("keys");
                }}
              >
                Continue with {preset.name}
              </Button>
            ) : step === "keys" ? (
              <Button variant="primary" onClick={() => go("track")}>
                Next
              </Button>
            ) : step === "track" ? (
              <Button
                variant="primary"
                disabled={update.isPending || !onboarding.data}
                onClick={() => void saveTrack()}
              >
                Next
              </Button>
            ) : (
              <Button variant="primary" disabled={update.isPending} onClick={() => void finish()}>
                Start exploring
              </Button>
            )
          }
        />
      </main>
    </div>
  );
}
