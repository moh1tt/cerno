// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./client";

export type ChannelConfig = { kind: string; [key: string]: unknown };

export function useNotificationChannels() {
  return useQuery({
    queryKey: ["notifications", "channels"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/notifications/channels");
      if (error || !data) throw new Error("Failed to load notification channels");
      return data.data;
    },
  });
}

export function useUpdateNotificationChannels() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (channels: ChannelConfig[]) => {
      const { data, error } = await api.PUT("/api/v1/notifications/channels", {
        body: { channels },
      });
      if (error || !data) throw new Error("Failed to save notification channels");
      return data.data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications", "channels"] }),
  });
}

export function useTestNotificationChannel() {
  return useMutation({
    mutationFn: async (channel: ChannelConfig) => {
      const { data, error } = await api.POST("/api/v1/notifications/channels/test", {
        body: channel,
      });
      if (error || !data) throw new Error("Test request failed");
      return data.data;
    },
  });
}
