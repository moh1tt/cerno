// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Alerts page (P2-06, AL-1..AL-6): rule manager + notification inbox.
 * Two tabs: Rules (CRUD) | Inbox (history, mark read).
 */
import { useState } from "react";

import { EmptyState, ErrorState, Skeleton, cn } from "@cerno/ui";

import {
  type AlertRule,
  type AlertRuleIn,
  useAlertInbox,
  useAlertRules,
  useCreateAlertRule,
  useDeleteAlertRule,
  useMarkAllAlertsRead,
  useMarkAlertRead,
  useToggleAlertRule,
  useUpdateAlertRule,
} from "../lib/api/use-alerts";
import { AlertRuleForm } from "./alert-rule-form";

type Tab = "rules" | "inbox";

// ---------------------------------------------------------------------------
// Rule card
// ---------------------------------------------------------------------------

function RuleCard({
  rule,
  onEdit,
  onToggle,
  onDelete,
}: {
  rule: AlertRule;
  onEdit: () => void;
  onToggle: () => void;
  onDelete: () => void;
}) {
  return (
    <div className="rounded-card border border-subtle bg-surface p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="font-medium text-primary truncate">{rule.name}</span>
            <span
              className={cn(
                "shrink-0 rounded-full px-1.5 py-0.5 text-micro font-medium",
                rule.enabled ? "bg-up/15 text-up" : "bg-surface-2 text-tertiary",
              )}
            >
              {rule.enabled ? "Active" : "Paused"}
            </span>
          </div>
          <p className="mt-0.5 text-micro text-secondary">
            <span className="font-mono">
              {rule.scope_kind === "ticker" ? rule.scope_value : rule.scope_kind}
            </span>
            {" · "}
            <span className="font-mono">
              {rule.field} {rule.op} {rule.threshold}
            </span>
            {" · "}
            cooldown {rule.cooldown_minutes}m
          </p>
          {rule.last_fired_at && (
            <p className="mt-0.5 text-micro text-tertiary">
              Last fired: {new Date(rule.last_fired_at).toLocaleString()}
            </p>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            onClick={onToggle}
            className="rounded px-2 py-1 text-micro text-secondary hover:bg-surface-2 hover:text-primary"
          >
            {rule.enabled ? "Pause" : "Resume"}
          </button>
          <button
            onClick={onEdit}
            className="rounded px-2 py-1 text-micro text-secondary hover:bg-surface-2 hover:text-primary"
          >
            Edit
          </button>
          <button
            onClick={onDelete}
            className="rounded px-2 py-1 text-micro text-secondary hover:bg-surface-2 hover:text-down"
          >
            Delete
          </button>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Rules tab
// ---------------------------------------------------------------------------

function RulesTab() {
  const rulesQuery = useAlertRules();
  const createMutation = useCreateAlertRule();
  const toggleMutation = useToggleAlertRule();
  const deleteMutation = useDeleteAlertRule();

  const [showForm, setShowForm] = useState(false);
  const [editingRule, setEditingRule] = useState<AlertRule | null>(null);

  const updateMutation = useUpdateAlertRule(editingRule?.id ?? 0);

  const handleCreate = (body: AlertRuleIn) => {
    createMutation.mutate(body, { onSuccess: () => setShowForm(false) });
  };

  const handleUpdate = (body: AlertRuleIn) => {
    updateMutation.mutate(body, { onSuccess: () => setEditingRule(null) });
  };

  const rules = rulesQuery.data?.data.rules ?? [];

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-dense text-secondary">
          {rules.length} rule{rules.length !== 1 ? "s" : ""}
        </span>
        {!showForm && !editingRule && (
          <button
            onClick={() => setShowForm(true)}
            className="rounded bg-brand px-3 py-1.5 text-dense font-medium text-on-brand hover:opacity-90"
          >
            New alert
          </button>
        )}
      </div>

      {/* Create form */}
      {showForm && (
        <div className="rounded-card border border-brand/40 bg-surface-2 p-4">
          <h3 className="mb-3 text-dense font-semibold text-primary">New alert rule</h3>
          <AlertRuleForm
            onSubmit={handleCreate}
            onCancel={() => setShowForm(false)}
            isPending={createMutation.isPending}
          />
        </div>
      )}

      {/* Edit form */}
      {editingRule && (
        <div className="rounded-card border border-brand/40 bg-surface-2 p-4">
          <h3 className="mb-3 text-dense font-semibold text-primary">Edit: {editingRule.name}</h3>
          <AlertRuleForm
            initial={editingRule}
            onSubmit={handleUpdate}
            onCancel={() => setEditingRule(null)}
            isPending={updateMutation.isPending}
          />
        </div>
      )}

      {/* Rule list */}
      {rulesQuery.isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-16 w-full rounded-card" />
          ))}
        </div>
      ) : rulesQuery.isError ? (
        <ErrorState detail="Could not load alert rules." />
      ) : rules.length === 0 && !showForm ? (
        <EmptyState
          title="No alert rules"
          description="Create a rule to be notified when a condition is met."
        />
      ) : (
        <div className="flex flex-col gap-2">
          {rules.map((rule) => (
            <RuleCard
              key={rule.id}
              rule={rule}
              onEdit={() => {
                setEditingRule(rule);
                setShowForm(false);
              }}
              onToggle={() => toggleMutation.mutate(rule.id)}
              onDelete={() => deleteMutation.mutate(rule.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Inbox tab
// ---------------------------------------------------------------------------

function InboxTab() {
  const inboxQuery = useAlertInbox();
  const markReadMutation = useMarkAlertRead();
  const markAllMutation = useMarkAllAlertsRead();

  const events = inboxQuery.data?.data.events ?? [];
  const unreadCount = inboxQuery.data?.data.unread_count ?? 0;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-dense text-secondary">
          {unreadCount > 0 && (
            <span className="mr-2 rounded-full bg-brand px-1.5 py-0.5 text-micro font-semibold text-on-brand">
              {unreadCount}
            </span>
          )}
          {events.length} notification{events.length !== 1 ? "s" : ""}
        </span>
        {unreadCount > 0 && (
          <button
            onClick={() => markAllMutation.mutate()}
            disabled={markAllMutation.isPending}
            className="text-micro text-brand hover:underline disabled:opacity-50"
          >
            Mark all read
          </button>
        )}
      </div>

      {inboxQuery.isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full rounded-card" />
          ))}
        </div>
      ) : inboxQuery.isError ? (
        <ErrorState detail="Could not load alert inbox." />
      ) : events.length === 0 ? (
        <EmptyState
          title="Inbox is empty"
          description="Alert notifications appear here when rules fire."
        />
      ) : (
        <div className="flex flex-col gap-1">
          {events.map((event) => (
            <div
              key={event.id}
              className={cn(
                "flex items-start gap-3 rounded-card border p-3 transition-colors",
                event.read ? "border-subtle bg-surface" : "border-brand/30 bg-brand/5",
              )}
            >
              <div className="mt-0.5 shrink-0">
                {!event.read && <span className="inline-block h-2 w-2 rounded-full bg-brand" />}
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-dense text-primary">{event.message}</p>
                <p className="mt-0.5 text-micro text-tertiary">
                  {new Date(event.fired_at).toLocaleString()}
                  {event.ticker && (
                    <>
                      {" "}
                      · <span className="font-semibold">{event.ticker}</span>
                    </>
                  )}
                </p>
              </div>
              {!event.read && (
                <button
                  onClick={() => markReadMutation.mutate(event.id)}
                  disabled={markReadMutation.isPending}
                  className="shrink-0 rounded px-2 py-1 text-micro text-secondary hover:text-primary"
                >
                  Dismiss
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export function AlertsPage() {
  const [tab, setTab] = useState<Tab>("rules");
  const inboxQuery = useAlertInbox();
  const unread = inboxQuery.data?.data.unread_count ?? 0;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 px-4 py-6 sm:px-6">
      <h1 className="text-section font-semibold text-primary">Alerts</h1>

      {/* Tab bar */}
      <div className="flex gap-1 rounded-card border border-subtle bg-surface-2 p-0.5 self-start">
        {(["rules", "inbox"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={cn(
              "flex items-center gap-1.5 rounded px-3 py-1.5 text-dense font-medium transition-colors",
              tab === t ? "bg-brand text-on-brand" : "text-secondary hover:text-primary",
            )}
          >
            {t === "rules" ? "Rules" : "Inbox"}
            {t === "inbox" && unread > 0 && (
              <span className="rounded-full bg-on-brand/20 px-1 text-micro">{unread}</span>
            )}
          </button>
        ))}
      </div>

      {tab === "rules" ? <RulesTab /> : <InboxTab />}
    </div>
  );
}
