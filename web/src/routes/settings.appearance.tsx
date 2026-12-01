// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";
import type { ReactNode } from "react";

import { DeltaBadge, cn } from "@cerno/ui";

import { PageHeader } from "../pages/placeholder";
import { type Density, type ThemePref, useShell } from "../shell/store";

export const Route = createFileRoute("/settings/appearance")({
  component: AppearancePage,
});

function Choice<T extends string>({
  legend,
  value,
  options,
  onChange,
}: {
  legend: string;
  value: T;
  options: { value: T; label: string; hint?: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-md font-medium">{legend}</legend>
      <div role="radiogroup" aria-label={legend} className="flex flex-wrap gap-2">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={value === o.value}
            onClick={() => onChange(o.value)}
            className={cn(
              "flex min-w-28 flex-col items-start rounded-button border px-3 py-2 text-left",
              value === o.value
                ? "border-accent bg-accent-tint text-primary"
                : "border-subtle bg-surface text-secondary hover:border-strong",
            )}
          >
            <span className="text-body font-medium">{o.label}</span>
            {o.hint && <span className="text-micro text-tertiary">{o.hint}</span>}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function Section({ children }: { children: ReactNode }) {
  return <section className="rounded-card border border-subtle bg-surface p-4">{children}</section>;
}

function AppearancePage() {
  const { theme, density, colorBlind, setPref } = useShell();
  return (
    <div className="flex max-w-2xl flex-col gap-5 p-4 md:p-6">
      <PageHeader title="Appearance" description="Saved in this browser." />
      <Section>
        <Choice<ThemePref>
          legend="Theme"
          value={theme}
          onChange={(v) => setPref("theme", v)}
          options={[
            { value: "dark", label: "Dark", hint: "Default" },
            { value: "light", label: "Light" },
            { value: "system", label: "System", hint: "Follow the OS" },
            { value: "terminal", label: "Terminal", hint: "Phosphor green" },
            { value: "cappuccino", label: "Cappuccino", hint: "Warm cream" },
            { value: "mocha", label: "Mocha", hint: "Espresso dark" },
          ]}
        />
      </Section>
      <Section>
        <Choice<Density>
          legend="Density"
          value={density}
          onChange={(v) => setPref("density", v)}
          options={[
            { value: "compact", label: "Compact", hint: "28 px rows" },
            { value: "default", label: "Default", hint: "32 px rows" },
            { value: "comfortable", label: "Comfortable", hint: "40 px rows" },
          ]}
        />
      </Section>
      <Section>
        <label className="flex cursor-pointer items-start gap-3">
          <input
            type="checkbox"
            checked={colorBlind}
            onChange={(e) => setPref("colorBlind", e.target.checked)}
            className="mt-1 size-4 accent-(--accent)"
          />
          <span className="flex flex-col gap-1">
            <span className="text-md font-medium">Colour-blind palette</span>
            <span className="text-body text-secondary">
              Blue for up and orange for down instead of green and red. Changes always carry a sign
              either way.
            </span>
            <span className="flex gap-3 pt-1">
              <DeltaBadge value={1.24} glyph />
              <DeltaBadge value={-0.87} glyph />
            </span>
          </span>
        </label>
      </Section>
    </div>
  );
}
