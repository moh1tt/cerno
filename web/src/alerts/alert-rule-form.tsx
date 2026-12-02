// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Alert rule create/edit form modal (P2-06, AL-1..AL-3).
 * Covers: type, scope (ticker/watchlist/all), field, op, threshold, channels, cooldown.
 */
import { useState } from "react";

import { cn } from "@cerno/ui";

import {
  ALERT_FIELDS,
  ALERT_OPS,
  ALERT_TYPES,
  type AlertRule,
  type AlertRuleIn,
} from "../lib/api/use-alerts";

const CHANNEL_KINDS = [
  { id: "in_app", label: "In-app inbox" },
  { id: "discord_webhook", label: "Discord webhook" },
  { id: "slack_webhook", label: "Slack webhook" },
  { id: "smtp", label: "Email (SMTP)" },
  { id: "telegram", label: "Telegram bot" },
  { id: "ntfy", label: "ntfy.sh" },
] as const;

type ChannelKind = (typeof CHANNEL_KINDS)[number]["id"];

interface ChannelEntry {
  kind: ChannelKind;
  url?: string;
  topic?: string;
  server?: string;
  bot_token?: string;
  chat_id?: string;
  host?: string;
  port?: number;
  username?: string;
  password?: string;
  from?: string;
  to?: string;
}

interface AlertRuleFormProps {
  initial?: AlertRule;
  onSubmit: (body: AlertRuleIn) => void;
  onCancel: () => void;
  isPending?: boolean;
}

function defaultChannels(): ChannelEntry[] {
  return [{ kind: "in_app" }];
}

export function AlertRuleForm({ initial, onSubmit, onCancel, isPending }: AlertRuleFormProps) {
  const [name, setName] = useState(initial?.name ?? "");
  const [alertType, setAlertType] = useState(initial?.alert_type ?? "price_cross");
  const [scopeKind, setScopeKind] = useState(initial?.scope_kind ?? "ticker");
  const [scopeValue, setScopeValue] = useState(initial?.scope_value ?? "");
  const [field, setField] = useState(initial?.field ?? "price");
  const [op, setOp] = useState(initial?.op ?? ">=");
  const [threshold, setThreshold] = useState(String(initial?.threshold ?? ""));
  const [cooldown, setCooldown] = useState(String(initial?.cooldown_minutes ?? "60"));
  const [channels, setChannels] = useState<ChannelEntry[]>(
    (initial?.channels as ChannelEntry[] | undefined) ?? defaultChannels(),
  );

  const availableFields = ALERT_FIELDS[alertType] ?? ["price"];
  // Derive effective field: if current field isn't in this type's list, use the first available
  const effectiveField = availableFields.includes(field) ? field : (availableFields[0] ?? "price");

  const addChannel = () => setChannels((prev) => [...prev, { kind: "in_app" }]);

  const updateChannel = (i: number, patch: Partial<ChannelEntry>) => {
    setChannels((prev) => prev.map((c, idx) => (idx === i ? { ...c, ...patch } : c)));
  };

  const removeChannel = (i: number) => {
    setChannels((prev) => prev.filter((_, idx) => idx !== i));
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const t = parseFloat(threshold);
    if (isNaN(t)) return;
    onSubmit({
      name,
      alert_type: alertType,
      scope_kind: scopeKind,
      scope_value: scopeValue,
      field: effectiveField,
      op,
      threshold: t,
      cooldown_minutes: parseInt(cooldown, 10) || 60,
      channels: channels as unknown as Array<Record<string, unknown>>,
      enabled: initial?.enabled ?? true,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      {/* Name */}
      <div>
        <label className="block text-micro text-secondary">Name</label>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          maxLength={128}
          placeholder="e.g. AAPL price alert"
          className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
        />
      </div>

      {/* Alert type */}
      <div>
        <label className="block text-micro text-secondary">Type</label>
        <select
          value={alertType}
          onChange={(e) => setAlertType(e.target.value)}
          className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
        >
          {ALERT_TYPES.map((t) => (
            <option key={t.id} value={t.id}>
              {t.label}
            </option>
          ))}
        </select>
      </div>

      {/* Scope */}
      <div className="flex gap-3">
        <div className="flex-shrink-0">
          <label className="block text-micro text-secondary">Scope</label>
          <select
            value={scopeKind}
            onChange={(e) => setScopeKind(e.target.value)}
            className="mt-0.5 rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          >
            <option value="ticker">Ticker</option>
            <option value="watchlist">Watchlist ID</option>
            <option value="all">All US</option>
          </select>
        </div>
        {scopeKind !== "all" && (
          <div className="flex-1">
            <label className="block text-micro text-secondary">
              {scopeKind === "ticker" ? "Symbol" : "Watchlist ID"}
            </label>
            <input
              value={scopeValue}
              onChange={(e) => setScopeValue(e.target.value.toUpperCase())}
              required={scopeKind !== "all"}
              placeholder={scopeKind === "ticker" ? "e.g. AAPL" : "e.g. 1"}
              className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
          </div>
        )}
      </div>

      {/* Condition */}
      <div className="flex gap-2">
        <div className="flex-1">
          <label className="block text-micro text-secondary">Field</label>
          <select
            value={effectiveField}
            onChange={(e) => setField(e.target.value)}
            className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          >
            {availableFields.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </div>
        <div className="w-20">
          <label className="block text-micro text-secondary">Op</label>
          <select
            value={op}
            onChange={(e) => setOp(e.target.value)}
            className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          >
            {ALERT_OPS.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </div>
        <div className="w-28">
          <label className="block text-micro text-secondary">Threshold</label>
          <input
            type="number"
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
            required
            step="any"
            placeholder="e.g. 200"
            className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          />
        </div>
      </div>

      {/* Cooldown */}
      <div>
        <label className="block text-micro text-secondary">Cooldown (minutes)</label>
        <input
          type="number"
          value={cooldown}
          onChange={(e) => setCooldown(e.target.value)}
          min={1}
          max={10080}
          className="mt-0.5 w-32 rounded border border-subtle bg-surface px-2 py-1.5 text-dense text-primary focus:outline-none focus:ring-1 focus:ring-brand"
        />
        <p className="mt-0.5 text-micro text-tertiary">
          Minimum time between firings for the same rule.
        </p>
      </div>

      {/* Channels */}
      <div>
        <div className="mb-1 flex items-center justify-between">
          <label className="text-micro text-secondary">Notification channels</label>
          <button
            type="button"
            onClick={addChannel}
            className="text-micro text-brand hover:underline"
          >
            + Add channel
          </button>
        </div>
        <div className="flex flex-col gap-2">
          {channels.map((ch, i) => (
            <ChannelRow
              key={i}
              channel={ch}
              onChange={(patch) => updateChannel(i, patch)}
              onRemove={() => removeChannel(i)}
              canRemove={channels.length > 1}
            />
          ))}
        </div>
      </div>

      {/* Footer */}
      <div className="flex justify-end gap-2 pt-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded px-3 py-1.5 text-dense text-secondary hover:text-primary"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isPending || !name || !threshold}
          className="rounded bg-brand px-4 py-1.5 text-dense font-medium text-on-brand disabled:opacity-50"
        >
          {isPending ? "Saving…" : initial ? "Save changes" : "Create alert"}
        </button>
      </div>
    </form>
  );
}

// --- Channel row -------------------------------------------------------

interface ChannelRowProps {
  channel: ChannelEntry;
  onChange: (patch: Partial<ChannelEntry>) => void;
  onRemove: () => void;
  canRemove: boolean;
}

function ChannelRow({ channel, onChange, onRemove, canRemove }: ChannelRowProps) {
  return (
    <div className="rounded-card border border-subtle bg-surface-2 p-2">
      <div className="flex items-center gap-2">
        <select
          value={channel.kind}
          onChange={(e) => onChange({ kind: e.target.value as ChannelKind })}
          className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary"
        >
          {CHANNEL_KINDS.map((k) => (
            <option key={k.id} value={k.id}>
              {k.label}
            </option>
          ))}
        </select>
        {canRemove && (
          <button
            type="button"
            onClick={onRemove}
            className="text-micro text-tertiary hover:text-down"
          >
            ×
          </button>
        )}
      </div>
      {channel.kind === "discord_webhook" || channel.kind === "slack_webhook" ? (
        <input
          value={channel.url ?? ""}
          onChange={(e) => onChange({ url: e.target.value })}
          placeholder="Webhook URL"
          className={cn(
            "mt-1.5 w-full rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary",
            "focus:outline-none focus:ring-1 focus:ring-brand",
          )}
        />
      ) : channel.kind === "ntfy" ? (
        <div className="mt-1.5 flex gap-2">
          <input
            value={channel.topic ?? ""}
            onChange={(e) => onChange({ topic: e.target.value })}
            placeholder="Topic"
            className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          />
          <input
            value={channel.server ?? "https://ntfy.sh"}
            onChange={(e) => onChange({ server: e.target.value })}
            placeholder="Server URL"
            className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          />
        </div>
      ) : channel.kind === "telegram" ? (
        <div className="mt-1.5 flex gap-2">
          <input
            value={channel.bot_token ?? ""}
            onChange={(e) => onChange({ bot_token: e.target.value })}
            placeholder="Bot token"
            type="password"
            className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          />
          <input
            value={channel.chat_id ?? ""}
            onChange={(e) => onChange({ chat_id: e.target.value })}
            placeholder="Chat ID"
            className="w-28 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
          />
        </div>
      ) : channel.kind === "smtp" ? (
        <div className="mt-1.5 flex flex-col gap-1.5">
          <div className="flex gap-2">
            <input
              value={channel.host ?? ""}
              onChange={(e) => onChange({ host: e.target.value })}
              placeholder="SMTP host"
              className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
            <input
              value={String(channel.port ?? "465")}
              onChange={(e) => onChange({ port: parseInt(e.target.value, 10) })}
              placeholder="Port"
              type="number"
              className="w-20 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
          </div>
          <div className="flex gap-2">
            <input
              value={channel.username ?? ""}
              onChange={(e) => onChange({ username: e.target.value })}
              placeholder="Username"
              className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
            <input
              value={channel.password ?? ""}
              onChange={(e) => onChange({ password: e.target.value })}
              placeholder="Password"
              type="password"
              className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
          </div>
          <div className="flex gap-2">
            <input
              value={channel.from ?? ""}
              onChange={(e) => onChange({ from: e.target.value })}
              placeholder="From address"
              className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
            <input
              value={channel.to ?? ""}
              onChange={(e) => onChange({ to: e.target.value })}
              placeholder="To address"
              className="flex-1 rounded border border-subtle bg-surface px-2 py-1 text-micro text-primary focus:outline-none focus:ring-1 focus:ring-brand"
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
