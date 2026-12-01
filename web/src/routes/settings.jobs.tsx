// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState } from "react";

import { createFileRoute } from "@tanstack/react-router";
import { ListChecks } from "lucide-react";

import { EmptyState, ErrorState, Loading, ProgressBar, Skeleton } from "@cerno/ui";

import { Schedules } from "../jobs/schedules";
import { JobStateIcon, jobDetail, jobProgress, jobStateText, jobTone } from "../jobs/job-progress";
import { type JobInfo, isFinished, useJobs } from "../lib/api/use-jobs";
import { PageHeader } from "../pages/placeholder";

export const Route = createFileRoute("/settings/jobs")({
  component: SettingsJobsPage,
});

const time = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });

function when(job: JobInfo): string {
  if (job.next_run_at && isFinished(job))
    return `Next run ${time.format(new Date(job.next_run_at))}`;
  const at = job.finished_at ?? job.started_at ?? job.created_at;
  const verb = job.finished_at ? "Finished" : job.started_at ? "Started" : "Queued";
  return `${verb} ${time.format(new Date(at))}`;
}

function JobRow({ job }: { job: JobInfo }) {
  const detail = jobDetail(job);
  return (
    <li className="grid grid-cols-[1rem_1fr_auto] items-center gap-x-3 gap-y-1.5 px-4 py-3 md:grid-cols-[1rem_minmax(10rem,14rem)_1fr_auto]">
      <JobStateIcon job={job} />
      <span className="min-w-0 truncate text-body font-medium">
        {job.label}
        <span className="sr-only"> — {jobStateText(job)}</span>
      </span>
      <span className="text-right text-dense whitespace-nowrap text-tertiary tabular-nums md:order-last">
        {when(job)}
      </span>
      <div className="col-span-2 col-start-2 flex min-w-0 flex-col gap-1 md:col-span-1 md:col-start-auto">
        <ProgressBar
          label={job.label}
          value={jobProgress(job)}
          tone={jobTone(job)}
          valueText={detail}
        />
        <span className="truncate text-dense text-secondary tabular-nums">{detail}</span>
      </div>
    </li>
  );
}

function Section({ title, jobs }: { title: string; jobs: JobInfo[] }) {
  if (!jobs.length) return null;
  return (
    <section aria-label={title} className="flex max-w-4xl flex-col gap-2">
      <h2 className="text-micro font-medium text-tertiary uppercase">{title}</h2>
      <ul className="divide-y divide-(--border-subtle) rounded-card border border-subtle bg-surface">
        {jobs.map((j) => (
          <JobRow key={j.id} job={j} />
        ))}
      </ul>
    </section>
  );
}

const RECENT_DEFAULT = 10;

/** Jobs panel (§5.10): running and queued jobs with progress, then recent runs. */
export function SettingsJobsPage() {
  const { data, isPending, isError, refetch } = useJobs();
  const [showAllRecent, setShowAllRecent] = useState(false);
  const active = data?.filter((j) => !isFinished(j)) ?? [];
  const allRecent = data?.filter(isFinished) ?? [];
  const recent = showAllRecent ? allRecent : allRecent.slice(0, RECENT_DEFAULT);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5 px-4 py-6 sm:px-6">
      <PageHeader
        title="Jobs"
        description="Background syncs and calculations, live. Jobs plan their calls within each provider's free limits."
      />
      {isPending && (
        <Loading label="Loading jobs">
          <div className="flex max-w-4xl flex-col gap-2">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-14 w-full rounded-card" />
            ))}
          </div>
        </Loading>
      )}
      {isError && (
        <ErrorState detail="Couldn't reach the Cerno server." onRetry={() => void refetch()} />
      )}
      {data && !data.length && (
        <EmptyState
          icon={ListChecks}
          title="No background jobs yet"
          description="Runs show up here as they happen. The first sync starts when you finish setup; the rest follow the schedules below."
          className="max-w-4xl rounded-card border border-dashed border-strong"
        />
      )}
      <Section title="Running and queued" jobs={active} />
      <Schedules />
      <Section title="Recent" jobs={recent} />
      {!showAllRecent && allRecent.length > RECENT_DEFAULT && (
        <button
          type="button"
          onClick={() => setShowAllRecent(true)}
          className="max-w-4xl text-left text-dense text-secondary hover:text-primary"
        >
          Show all {allRecent.length} recent runs
        </button>
      )}
    </div>
  );
}
