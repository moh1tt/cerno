// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "./client";

export type AlertRule = Schemas["AlertRuleOut"];
export type AlertEvent = Schemas["AlertEventOut"];
export type AlertRuleIn = Schemas["AlertRuleIn"];

export const ALERT_TYPES = [
  { id: "price_cross", label: "Price Cross" },
  { id: "pct_move", label: "% Move" },
  { id: "rsi_level", label: "RSI Level" },
  { id: "volume_spike", label: "Volume Spike" },
  { id: "factor_cross", label: "Factor Percentile" },
  { id: "sentiment_spike", label: "Sentiment Spike" },
] as const;

export const ALERT_FIELDS: Record<string, string[]> = {
  price_cross: ["price"],
  pct_move: ["pct_chg_1d", "pct_chg_1w", "pct_chg_1m"],
  rsi_level: ["rsi_14"],
  volume_spike: ["volume_ratio"],
  factor_cross: ["cerno_score", "quality_pct", "momentum_pct", "value_pct", "growth_pct"],
  sentiment_spike: ["sentiment_score", "buzz_z", "surprise_z"],
};

const OPS = [">=", "<=", ">", "<", "=", "!="] as const;
export const ALERT_OPS = OPS;

/** All alert rules. */
export function useAlertRules() {
  return useQuery({
    queryKey: ["alerts", "rules"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/alerts/rules");
      if (error || !data) throw new Error("alerts/rules failed");
      return data;
    },
    refetchInterval: 30_000,
  });
}

/** Inbox: recent alert events. */
export function useAlertInbox(unreadOnly = false) {
  return useQuery({
    queryKey: ["alerts", "inbox", unreadOnly],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/alerts/inbox", {
        params: { query: { unread_only: unreadOnly } },
      });
      if (error || !data) throw new Error("alerts/inbox failed");
      return data;
    },
    refetchInterval: 15_000,
  });
}

/** Create a new alert rule. */
export function useCreateAlertRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: AlertRuleIn) => {
      const { data, error } = await api.POST("/api/v1/alerts/rules", { body });
      if (error || !data) throw new Error("create alert rule failed");
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", "rules"] }),
  });
}

/** Update an existing alert rule. */
export function useUpdateAlertRule(ruleId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: AlertRuleIn) => {
      const { data, error } = await api.PUT("/api/v1/alerts/rules/{rule_id}", {
        params: { path: { rule_id: ruleId } },
        body,
      });
      if (error || !data) throw new Error("update alert rule failed");
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", "rules"] }),
  });
}

/** Toggle a rule's enabled state. */
export function useToggleAlertRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (ruleId: number) => {
      const { data, error } = await api.PATCH("/api/v1/alerts/rules/{rule_id}/toggle", {
        params: { path: { rule_id: ruleId } },
      });
      if (error || !data) throw new Error("toggle alert rule failed");
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", "rules"] }),
  });
}

/** Delete an alert rule. */
export function useDeleteAlertRule() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (ruleId: number) => {
      const { error } = await api.DELETE("/api/v1/alerts/rules/{rule_id}", {
        params: { path: { rule_id: ruleId } },
      });
      if (error) throw new Error("delete alert rule failed");
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", "rules"] }),
  });
}

/** Mark a single event as read. */
export function useMarkAlertRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (eventId: number) => {
      const { data, error } = await api.POST("/api/v1/alerts/inbox/{event_id}/read", {
        params: { path: { event_id: eventId } },
      });
      if (error || !data) throw new Error("mark alert read failed");
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", "inbox"] }),
  });
}

/** Mark all inbox events as read. */
export function useMarkAllAlertsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST("/api/v1/alerts/inbox/read-all");
      if (error || !data) throw new Error("mark all alerts read failed");
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", "inbox"] }),
  });
}
