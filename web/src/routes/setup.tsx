// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";

import { PRESETS, type PresetId } from "../setup/presets";
import { STEPS, type StepId, Wizard, type WizardSearch } from "../setup/wizard";

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T | undefined {
  return allowed.find((a) => a === value);
}

export const Route = createFileRoute("/setup")({
  validateSearch: (search: Record<string, unknown>): WizardSearch => {
    const step = oneOf<StepId>(
      search.step,
      STEPS.map((s) => s.id),
    );
    const preset = oneOf<PresetId>(
      search.preset,
      PRESETS.map((p) => p.id),
    );
    const provider =
      typeof search.provider === "string" && /^[a-z0-9_]{1,64}$/.test(search.provider)
        ? search.provider
        : undefined;
    return {
      ...(step ? { step } : {}),
      ...(preset ? { preset } : {}),
      ...(provider ? { provider } : {}),
    };
  },
  component: SetupPage,
});

function SetupPage() {
  return <Wizard search={Route.useSearch()} />;
}
