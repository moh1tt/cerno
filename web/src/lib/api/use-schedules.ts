// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { live } from "../ws/socket";
import { type Schemas, api } from "./client";
import { type JobInfo, isFinished, upsertJob } from "./use-jobs";

export type ScheduleInfo = Schemas["ScheduleInfo"];
export type ScheduleUpdate = Schemas["ScheduleUpdate"];

/** Job schedules with next and last run; refetched when a run finishes. */
export function useSchedules() {
  const qc = useQueryClient();
  useEffect(
    () =>
      live.subscribe("jobs", (data) => {
        if (isFinished(data as JobInfo)) void qc.invalidateQueries({ queryKey: ["schedules"] });
      }),
    [qc],
  );
  return useQuery({
    queryKey: ["schedules"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/jobs/schedules");
      if (error || !data) throw new Error("Couldn't load schedules");
      return data.data;
    },
    retry: 1,
  });
}

function detail(error: unknown, fallback: string): string {
  const d = (error as { detail?: unknown } | undefined)?.detail;
  return typeof d === "string" ? d : fallback;
}

/** Change a schedule, reset it, or turn the job off/on. */
export function useUpdateSchedule(kind: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (change: Partial<ScheduleUpdate>) => {
      const { data, error } = await api.PUT("/api/v1/jobs/schedules/{kind}", {
        params: { path: { kind } },
        body: { reset: false, ...change },
      });
      if (error || !data) throw new Error(detail(error, "Couldn't save the schedule"));
      return data;
    },
    onSuccess: (updated) =>
      qc.setQueryData<ScheduleInfo[]>(["schedules"], (old) =>
        old?.map((s) => (s.kind === updated.kind ? updated : s)),
      ),
  });
}

/** Run a job now. */
export function useRunNow(kind: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      // No body, but mutating endpoints only accept JSON requests (cross-site protection).
      const { data, error } = await api.POST("/api/v1/jobs/schedules/{kind}/run", {
        params: { path: { kind } },
        headers: { "Content-Type": "application/json" },
      });
      if (error || !data) throw new Error("Couldn't start the job");
      return data;
    },
    onSuccess: (job) =>
      qc.setQueryData<JobInfo[]>(["jobs"], (old) => (old ? upsertJob(old, job) : [job])),
  });
}
