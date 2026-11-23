// SPDX-License-Identifier: AGPL-3.0-or-later
/** One dataset on the Data Health page (§5.10). */
import { Check, RefreshCw, X } from "lucide-react";
import type { ReactNode } from "react";

import { Button, ProgressBar, ProviderBadge, cn } from "@cerno/ui";

import { jobDetail, jobProgress, jobTone } from "../jobs/job-progress";
import { type DatasetHealth, useSyncDataset } from "../lib/api/use-datasets";
import { isFinished } from "../lib/api/use-jobs";

export const DATASET_STATUS = {
  failing: { text: "Failing checks", dot: "bg-down" },
  stale: { text: "Stale", dot: "bg-warn" },
  ok: { text: "Fresh", dot: "bg-up" },
  empty: { text: "No data yet", dot: "bg-tertiary" },
  demo: { text: "Demo data", dot: "bg-accent" },
} as const;

type StatusKey = keyof typeof DATASET_STATUS;

const ago = new Intl.RelativeTimeFormat("en-US", { numeric: "auto" });
/** "2 days ago" / "in 3 hours"; `now` is injectable for tests. */
export function relativeTime(iso: string, now = Date.now()): string {
  const minutes = Math.round((new Date(iso).getTime() - now) / 60_000);
  if (Math.abs(minutes) < 60) return ago.format(minutes, "minute");
  const hours = Math.round(minutes / 60);
  if (Math.abs(hours) < 48) return ago.format(hours, "hour");
  return ago.format(Math.round(hours / 24), "day");
}

/** "within 4 days" / "within 12 hours". */
export function maxAgeText(hours: number): string {
  return hours >= 48
    ? `within ${Math.round(hours / 24)} days`
    : `within ${Math.round(hours)} hours`;
}

export function DatasetStatus({ status }: { status: string }) {
  const s = DATASET_STATUS[status as StatusKey] ?? { text: status, dot: "bg-tertiary" };
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 text-dense whitespace-nowrap">
      <span aria-hidden className={cn("size-2 shrink-0 rounded-full", s.dot)} />
      <span className="font-medium">{s.text}</span>
    </span>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt className="text-micro text-tertiary">{label}</dt>
      <dd className="text-dense tabular-nums">{children}</dd>
    </div>
  );
}

export function DatasetCard({
  dataset: d,
  providerNames,
}: {
  dataset: DatasetHealth;
  providerNames: Readonly<Record<string, string>>;
}) {
  const sync = useSyncDataset(d.id);
  const job = d.job ?? null;
  const running = job != null && !isFinished(job);
  return (
    <li
      aria-label={d.label}
      className="flex min-w-0 flex-col gap-3 rounded-card border border-subtle bg-surface p-3"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-body font-semibold">{d.label}</h3>
          <p className="text-dense text-secondary">{d.description}</p>
        </div>
        <DatasetStatus status={d.status} />
      </div>

      <dl className="grid grid-cols-3 gap-x-4 gap-y-2">
        <Fact label="Rows">{d.rows.toLocaleString("en-US")}</Fact>
        <Fact label="Newest">
          {d.latest ? (
            <time dateTime={d.latest} title={new Date(d.latest).toLocaleString()}>
              {relativeTime(d.latest)}
            </time>
          ) : (
            "—"
          )}
        </Fact>
        <Fact label="Expected">
          {d.max_age_hours ? maxAgeText(d.max_age_hours) : "No schedule"}
        </Fact>
      </dl>

      {d.providers.length > 0 && (
        <ul aria-label="Rows by provider" className="flex flex-wrap gap-x-4 gap-y-1">
          {d.providers.map((p) => (
            <li key={p.provider} className="flex items-center gap-1.5 text-dense">
              <ProviderBadge id={p.provider} name={providerNames[p.provider] ?? p.provider} />
              <span className="text-tertiary tabular-nums">{p.rows.toLocaleString("en-US")}</span>
            </li>
          ))}
        </ul>
      )}

      {d.checks.length > 0 && d.rows > 0 && (
        <ul aria-label="Checks" className="flex flex-col gap-1">
          {d.checks.map((c) => (
            <li key={c.id} className="flex items-start gap-1.5 text-dense">
              {c.failed ? (
                <X aria-hidden className="mt-0.5 size-3.5 shrink-0 text-down" />
              ) : (
                <Check aria-hidden className="mt-0.5 size-3.5 shrink-0 text-up" />
              )}
              <span className={c.failed ? undefined : "text-secondary"}>
                {c.failed ? (
                  <>
                    <span className="tabular-nums">{c.failed.toLocaleString("en-US")}</span> ·{" "}
                    {c.label}
                  </>
                ) : (
                  <>No {c.label.charAt(0).toLowerCase() + c.label.slice(1)}</>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}

      {job && (
        <div className="flex flex-col gap-1">
          <ProgressBar
            label={`${d.label} sync`}
            value={jobProgress(job)}
            tone={jobTone(job)}
            valueText={jobDetail(job)}
          />
          <p className="text-micro text-secondary">
            {running ? jobDetail(job) : `Last sync: ${jobDetail(job)}`}
          </p>
        </div>
      )}

      {(d.sync_available || sync.error) && (
        <div className="mt-auto flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={running || sync.isPending}
            onClick={() => sync.mutate()}
          >
            <RefreshCw aria-hidden className="size-3.5" />
            {running ? "Syncing…" : "Sync now"}
          </Button>
          {sync.error && <span className="text-micro text-down">{sync.error.message}</span>}
        </div>
      )}
    </li>
  );
}
