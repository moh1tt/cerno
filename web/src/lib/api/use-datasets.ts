// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { live } from "../ws/socket";
import { type Schemas, api } from "./client";
import { type JobInfo, isFinished } from "./use-jobs";

export type DatasetHealth = Schemas["DatasetHealth"];

/** Attach a job update to its dataset (newest job wins). */
export function applyJob(datasets: readonly DatasetHealth[], job: JobInfo): DatasetHealth[] {
  return datasets.map((d) =>
    d.id === job.dataset && (!d.job || d.job.id === job.id || d.job.created_at <= job.created_at)
      ? { ...d, job }
      : d,
  );
}

/** Every dataset's rows, freshness, providers and checks. Job progress arrives live; a
 * finished job triggers a refetch so the counts catch up. */
export function useDatasets() {
  const qc = useQueryClient();
  useEffect(
    () =>
      live.subscribe("jobs", (data) => {
        const job = data as JobInfo;
        qc.setQueryData<DatasetHealth[]>(["datasets"], (old) => (old ? applyJob(old, job) : old));
        if (isFinished(job)) void qc.invalidateQueries({ queryKey: ["datasets"] });
      }),
    [qc],
  );
  return useQuery({
    queryKey: ["datasets"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/v1/datasets");
      if (error || !data) throw new Error("Couldn't load datasets");
      return data.data;
    },
    retry: 1,
  });
}

/** Refresh one dataset now. */
export function useSyncDataset(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      // No body, but mutating endpoints only accept JSON requests (cross-site protection).
      const { data, error } = await api.POST("/api/v1/datasets/{dataset_id}/sync", {
        params: { path: { dataset_id: id } },
        headers: { "Content-Type": "application/json" },
      });
      if (error || !data) throw new Error("Couldn't start the sync");
      return data;
    },
    onSuccess: (job) => {
      qc.setQueryData<DatasetHealth[]>(["datasets"], (old) => (old ? applyJob(old, job) : old));
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
