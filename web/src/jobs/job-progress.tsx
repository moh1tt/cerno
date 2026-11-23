// SPDX-License-Identifier: AGPL-3.0-or-later
/** Shared job display: the wizard's bootstrap checklist (§5.9) and the Jobs panel (§5.10). */
import { Check, Loader2, Minus, X } from "lucide-react";

import { ProgressBar, type ProgressTone, cn } from "@cerno/ui";

import { type BootstrapItem, type JobInfo, formatEta } from "../lib/api/use-jobs";

/** 0–1, or null while running with an unknown size (indeterminate). */
export function jobProgress(job: JobInfo): number | null {
  if (job.state === "succeeded") return 1;
  if (job.total) return job.done / job.total;
  return job.state === "running" ? null : 0;
}

export function jobTone(job: JobInfo): ProgressTone {
  if (job.state === "succeeded") return "success";
  if (job.state === "failed") return "error";
  if (job.state === "skipped") return "muted";
  return "default";
}

/** "120 of 500 symbols · about 2 min left", or the job's own message once finished. */
export function jobDetail(job: JobInfo): string {
  const counts =
    job.total != null
      ? `${job.done.toLocaleString("en-US")} of ${job.total.toLocaleString("en-US")} ${job.unit}`
      : job.done
        ? `${job.done.toLocaleString("en-US")} ${job.unit}`
        : "";
  if (job.state === "queued") return "Waiting to start";
  if (job.state === "running") {
    const eta = formatEta(job.eta_seconds);
    return (
      [counts, job.message, eta && `about ${eta} left`].filter(Boolean).join(" · ") || "Starting…"
    );
  }
  if (job.state === "succeeded") return job.message || counts || "Done";
  return job.message || (job.state === "failed" ? "Failed" : "Skipped");
}

export function JobStateIcon({
  job,
  className,
}: {
  job: Pick<JobInfo, "state"> | null;
  className?: string;
}) {
  const cls = cn("size-3.5 shrink-0", className);
  if (!job) return <Minus aria-hidden className={cn(cls, "text-tertiary")} />;
  if (job.state === "succeeded") return <Check aria-hidden className={cn(cls, "text-up")} />;
  if (job.state === "failed") return <X aria-hidden className={cn(cls, "text-down")} />;
  if (job.state === "skipped") return <Minus aria-hidden className={cn(cls, "text-tertiary")} />;
  if (job.state === "running")
    return (
      <Loader2
        aria-hidden
        className={cn(cls, "animate-spin text-accent motion-reduce:animate-none")}
      />
    );
  return <span aria-hidden className={cn(cls, "rounded-full border border-strong")} />;
}

const STATE_TEXT: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Done",
  failed: "Failed",
  skipped: "Skipped",
};
export const jobStateText = (job: Pick<JobInfo, "state">) => STATE_TEXT[job.state] ?? job.state;

/** One checklist row: dataset, state, bar, detail. */
export function BootstrapRow({ item, demo }: { item: BootstrapItem; demo: boolean }) {
  const job = item.job ?? null;
  let detail: string;
  let value: number | null = 0;
  let tone: ProgressTone = "muted";
  if (job) {
    detail = jobDetail(job);
    value = jobProgress(job);
    tone = jobTone(job);
  } else if (!item.available) {
    detail = demo ? "Using demo data" : "Syncs automatically in a later update";
    value = demo ? 1 : 0;
  } else detail = "Not started";
  return (
    <li className="grid grid-cols-[1rem_7rem_1fr] items-center gap-x-3 gap-y-1 py-2.5 sm:grid-cols-[1rem_8rem_1fr_minmax(0,20rem)]">
      {job ? (
        <JobStateIcon job={job} />
      ) : demo && !item.available ? (
        <Check aria-hidden className="size-3.5 text-secondary" />
      ) : (
        <Minus aria-hidden className="size-3.5 text-tertiary" />
      )}
      <span className="text-body font-medium">
        {item.label}
        {job && <span className="sr-only"> — {jobStateText(job)}</span>}
      </span>
      <ProgressBar label={`${item.label} sync`} value={value} tone={tone} valueText={detail} />
      <span className="col-span-2 col-start-2 truncate text-dense text-secondary tabular-nums sm:col-span-1 sm:col-start-auto">
        {detail}
      </span>
    </li>
  );
}
