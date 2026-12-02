// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";

import { cn } from "@cerno/ui";

import {
  type ChannelConfig,
  useNotificationChannels,
  useTestNotificationChannel,
  useUpdateNotificationChannels,
} from "../lib/api/use-notifications";

export const Route = createFileRoute("/settings/notifications")({
  component: SettingsNotificationsPage,
});

// ---------------------------------------------------------------------------
// Channel definitions
// ---------------------------------------------------------------------------

type ChannelKind = "in_app" | "discord_webhook" | "slack_webhook" | "smtp" | "telegram" | "ntfy";

interface ChannelDef {
  kind: ChannelKind;
  label: string;
  hint: string;
  alwaysOn?: boolean;
  fields: FieldDef[];
}

interface FieldDef {
  key: string;
  label: string;
  placeholder?: string;
  type?: "text" | "password" | "number";
  width?: "full" | "half" | "quarter";
}

const CHANNEL_DEFS: ChannelDef[] = [
  {
    kind: "in_app",
    label: "In-app inbox",
    hint: "Notifications always appear in the Alerts inbox.",
    alwaysOn: true,
    fields: [],
  },
  {
    kind: "discord_webhook",
    label: "Discord",
    hint: "Post to a Discord channel via an incoming webhook.",
    fields: [
      {
        key: "url",
        label: "Webhook URL",
        placeholder: "https://discord.com/api/webhooks/…",
        width: "full",
      },
    ],
  },
  {
    kind: "slack_webhook",
    label: "Slack",
    hint: "Post to a Slack channel via an incoming webhook.",
    fields: [
      {
        key: "url",
        label: "Webhook URL",
        placeholder: "https://hooks.slack.com/services/…",
        width: "full",
      },
    ],
  },
  {
    kind: "telegram",
    label: "Telegram",
    hint: "Send via a Telegram bot you control.",
    fields: [
      {
        key: "bot_token",
        label: "Bot token",
        placeholder: "1234567890:ABC…",
        type: "password",
        width: "half",
      },
      { key: "chat_id", label: "Chat ID", placeholder: "-100…", width: "half" },
    ],
  },
  {
    kind: "ntfy",
    label: "ntfy.sh",
    hint: "Push via ntfy — works with the app or self-hosted server.",
    fields: [
      { key: "topic", label: "Topic", placeholder: "my-cerno-alerts", width: "half" },
      { key: "server", label: "Server", placeholder: "https://ntfy.sh", width: "half" },
    ],
  },
  {
    kind: "smtp",
    label: "Email (SMTP)",
    hint: "Send via your own mail server. Use app passwords for Gmail/Outlook.",
    fields: [
      { key: "host", label: "SMTP host", placeholder: "smtp.gmail.com", width: "half" },
      { key: "port", label: "Port", placeholder: "465", type: "number", width: "quarter" },
      { key: "username", label: "Username", placeholder: "you@example.com", width: "half" },
      { key: "password", label: "Password", type: "password", width: "half" },
      { key: "from", label: "From", placeholder: "you@example.com", width: "half" },
      { key: "to", label: "To", placeholder: "alerts@example.com", width: "half" },
    ],
  },
];

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function channelsToState(channels: ChannelConfig[]): Record<ChannelKind, ChannelConfig> {
  const state: Record<string, ChannelConfig> = { in_app: { kind: "in_app" } };
  for (const ch of channels) state[ch.kind] = ch;
  return state as Record<ChannelKind, ChannelConfig>;
}

function stateToChannels(
  state: Record<ChannelKind, ChannelConfig>,
  enabled: Set<ChannelKind>,
): ChannelConfig[] {
  return CHANNEL_DEFS.filter((d) => d.alwaysOn || enabled.has(d.kind)).map(
    (d) => state[d.kind] ?? { kind: d.kind },
  );
}

// ---------------------------------------------------------------------------
// Channel card
// ---------------------------------------------------------------------------

function ChannelCard({
  def,
  config,
  enabled,
  onToggle,
  onChange,
}: {
  def: ChannelDef;
  config: ChannelConfig;
  enabled: boolean;
  onToggle: () => void;
  onChange: (key: string, val: string) => void;
}) {
  const test = useTestNotificationChannel();
  const [testMsg, setTestMsg] = useState<{ ok: boolean; message: string } | null>(null);

  const handleTest = async () => {
    setTestMsg(null);
    const result = await test.mutateAsync(config);
    setTestMsg(result ?? { ok: false, message: "No response" });
  };

  return (
    <div
      className={cn(
        "rounded-card border p-4 transition-colors",
        enabled || def.alwaysOn ? "border-subtle bg-surface" : "border-subtle bg-canvas opacity-60",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <span className="font-medium text-primary">{def.label}</span>
          <p className="mt-0.5 text-micro text-secondary">{def.hint}</p>
        </div>
        {def.alwaysOn ? (
          <span className="shrink-0 rounded-full bg-up/15 px-2 py-0.5 text-micro font-medium text-up">
            Always on
          </span>
        ) : (
          <button
            type="button"
            role="switch"
            aria-checked={enabled}
            onClick={onToggle}
            className={cn(
              "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors",
              enabled ? "bg-accent" : "bg-hover",
            )}
          >
            <span
              className={cn(
                "inline-block h-4 w-4 rounded-full bg-white shadow transition-transform",
                enabled ? "translate-x-4" : "translate-x-0",
              )}
            />
          </button>
        )}
      </div>

      {(enabled || def.alwaysOn) && def.fields.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {def.fields.map((f) => (
            <div
              key={f.key}
              className={cn(
                f.width === "full" ? "w-full" : f.width === "quarter" ? "w-24" : "flex-1 min-w-36",
              )}
            >
              <label className="block text-micro text-secondary">{f.label}</label>
              <input
                type={f.type ?? "text"}
                value={String((config[f.key] as string | number | undefined) ?? "")}
                onChange={(e) => onChange(f.key, e.target.value)}
                placeholder={f.placeholder}
                className="mt-0.5 w-full rounded border border-subtle bg-canvas px-2 py-1.5 text-dense text-primary placeholder:text-tertiary focus:outline-none focus:ring-1 focus:ring-accent"
              />
            </div>
          ))}
          <div className="flex w-full items-center gap-3 pt-1">
            <button
              type="button"
              onClick={handleTest}
              disabled={test.isPending}
              className="rounded-button border border-subtle px-3 py-1 text-dense text-secondary hover:border-strong hover:text-primary disabled:opacity-50"
            >
              {test.isPending ? "Sending…" : "Send test"}
            </button>
            {testMsg && (
              <span className={cn("text-dense", testMsg.ok ? "text-up" : "text-down")}>
                {testMsg.message}
              </span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

function SettingsNotificationsPage() {
  const query = useNotificationChannels();
  const save = useUpdateNotificationChannels();

  const [state, setState] = useState<Record<ChannelKind, ChannelConfig> | null>(null);
  const [enabled, setEnabled] = useState<Set<ChannelKind> | null>(null);
  const [saved, setSaved] = useState(false);

  const channels = query.data?.channels ?? [];
  const resolvedState: Record<ChannelKind, ChannelConfig> = state ?? channelsToState(channels);
  const resolvedEnabled: Set<ChannelKind> =
    enabled ?? new Set(channels.map((c) => c.kind as ChannelKind));

  const toggle = (kind: ChannelKind) => {
    setEnabled((prev) => {
      const next = new Set(prev ?? resolvedEnabled);
      if (next.has(kind)) next.delete(kind);
      else next.add(kind);
      return next;
    });
  };

  const updateField = (kind: ChannelKind, key: string, val: string) => {
    setState((prev) => ({
      ...resolvedState,
      ...prev,
      [kind]: { ...(resolvedState[kind] ?? { kind }), [key]: val },
    }));
  };

  const handleSave = async () => {
    setSaved(false);
    await save.mutateAsync(stateToChannels(resolvedState, resolvedEnabled));
    setSaved(true);
    setTimeout(() => setSaved(false), 3000);
  };

  return (
    <div className="flex max-w-2xl flex-col gap-5 p-4 md:p-6">
      <div>
        <h1 className="text-section font-semibold text-primary">Notifications</h1>
        <p className="mt-1 text-body text-secondary">
          Configure where alerts are delivered. These defaults apply to new rules — you can override
          per rule.
        </p>
      </div>

      <div className="flex flex-col gap-3">
        {CHANNEL_DEFS.map((def) => (
          <ChannelCard
            key={def.kind}
            def={def}
            config={resolvedState[def.kind] ?? { kind: def.kind }}
            enabled={def.alwaysOn || resolvedEnabled.has(def.kind)}
            onToggle={() => toggle(def.kind)}
            onChange={(key, val) => updateField(def.kind, key, val)}
          />
        ))}
      </div>

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={handleSave}
          disabled={save.isPending}
          className="rounded-button bg-accent px-4 py-2 text-dense font-medium text-accent-contrast hover:opacity-90 disabled:opacity-50"
        >
          {save.isPending ? "Saving…" : "Save defaults"}
        </button>
        {saved && <span className="text-dense text-up">Saved.</span>}
        {save.isError && <span className="text-dense text-down">Save failed.</span>}
      </div>
    </div>
  );
}
