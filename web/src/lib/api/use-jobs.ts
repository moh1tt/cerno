// SPDX-License-Identifier: AGPL-3.0-or-later
import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { live } from "../ws/socket";
import { type Schemas, api } from "./client";

export type JobInfo = Schemas["JobInfo"];
export type BootstrapItem = Schemas["BootstrapItem"];

const FINISHED = new Set(["succeeded", "failed", "skipped"]);
export const isFinished = (job: JobInfo) => FINISHED.has(job.state);

/** Active jobs first (oldest first), then finished ones (newest first), as the server sorts. */
export function upsertJob(jobs: readonly JobInfo[], job: JobInfo): JobInfo[] {
  const all = [...jobs.filter((j) => j.id !== job.id), job];
  const active = all
    .filter((j) => !isFinished(j))
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const done = all
    .filter(isFinished)
    .sort((a, b) => (b.finished_at ?? b.created_at).localeCompare(a.finished_at ?? a.created_at));
  return [...active, ...done];
}

/** Point a bootstrap row at the newest job filling its dataset. */
export function applyToPlan(plan: readonly BootstrapItem[], job: JobInfo): BootstrapItem[] {
  return plan.map((item) =>
    item.dataset === job.dataset &&
    (!item.job || item.job.id === job.id || item.job.created_at <= job.created_at)
      ? { ...item, job }
      : item,
  );
}

function applyUpdate(qc: QueryClient, job: JobInfo) {
  qc.setQueryData<JobInfo[]>(["jobs"], (old) => (old ? upsertJob(old, job) : old));
  qc.setQueryData<BootstrapItem[]>(["bootstrap"], (old) => (old ? applyToPlan(old, job) : old));
}

/** Live job updates from the `jobs` channel into the query cache; refetch after reconnects. */
function useJobsChannel() {
  const qc = useQueryClient();
  useEffect(() => {
    const off = live.subscribe("jobs", (data) => applyUpdate(qc, data as JobInfo));
    let wasClosed = false;
    const offStatus = live.onStatus((s) => {
      if (s === "closed") wasClosed = true;
      if (s === "open" && wasClosed) {
        wasClosed = false;
        void qc.invalidateQueries({ queryKey: ["jobs"] });
        void qc.invalidateQueries({ queryKey: ["bootstrap"] });
      }
    });
    return () => {
      off();
      offStatus();
    };
  }, [qc]);
}

/** Running, queued and recent jobs, kept live. */
export function useJobs() {
  useJobsChannel();
  return useQuery({
    queryKey: ["jobs"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/jobs");
      if (error || !data) throw new Error("Couldn't load jobs");
      return data.data;
    },
    retry: 1,
  });
}

/** The first-sync checklist (setup wizard step 4), kept live. */
export function useBootstrap() {
  useJobsChannel();
  return useQuery({
    queryKey: ["bootstrap"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/jobs/bootstrap");
      if (error || !data) throw new Error("Couldn't load the sync plan");
      return data.data;
    },
  });
}

/** Start the first sync (jobs already running or done are left alone). */
export function useStartBootstrap() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      // No body, but mutating endpoints only accept JSON requests (cross-site protection).
      const { data, error } = await api.POST("/api/v1/jobs/bootstrap", {
        headers: { "Content-Type": "application/json" },
      });
      if (error || !data) throw new Error("Couldn't start the sync");
      return data.data;
    },
    onSuccess: (plan) => {
      qc.setQueryData(["bootstrap"], plan);
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}

/** "2 min 10 s" / "40 s". */
export function formatEta(seconds: number | null | undefined): string | null {
  if (seconds == null) return null;
  const s = Math.max(1, Math.round(seconds));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return s % 60 ? `${m} min ${s % 60} s` : `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}
