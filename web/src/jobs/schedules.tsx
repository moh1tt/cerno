// SPDX-License-Identifier: AGPL-3.0-or-later
/** Job schedules on the Jobs panel (§5.10; MD-22): when each job runs, its last run, and
 * Run now / Change / Turn off. */
import { X } from "lucide-react";
import { Dialog } from "radix-ui";
import { useId, useState } from "react";

import { Button, cn } from "@cerno/ui";

import {
  type ScheduleInfo,
  useRunNow,
  useSchedules,
  useUpdateSchedule,
} from "../lib/api/use-schedules";
import { PRESETS, type Preset, describeCron, fromPreset, toPreset } from "./cron";
import { JobStateIcon, jobStateText } from "./job-progress";

// Schedules are set in US Eastern, so every time here is shown in Eastern too.
const nextFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});
const lastFormat = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

const field =
  "h-8 rounded-button border border-strong bg-canvas px-2 text-body text-primary focus-visible:border-accent focus-visible:outline-none";

function ScheduleEditor({ schedule, onDone }: { schedule: ScheduleInfo; onDone: () => void }) {
  const ids = useId();
  const initial = toPreset(schedule.cron);
  const [preset, setPreset] = useState<Preset>(initial.preset);
  const [time, setTime] = useState(initial.time);
  const [custom, setCustom] = useState(schedule.cron ?? "");
  const update = useUpdateSchedule(schedule.kind);
  const cron = fromPreset(preset, time, custom);
  const timed = preset === "daily" || preset === "weekdays";
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        update.mutate({ cron }, { onSuccess: onDone });
      }}
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-dense text-secondary" htmlFor={`${ids}-p`}>
          Runs
          <select
            id={`${ids}-p`}
            className={field}
            value={preset}
            onChange={(e) => setPreset(e.target.value as Preset)}
          >
            {PRESETS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        {timed && (
          <label className="flex flex-col gap-1 text-dense text-secondary" htmlFor={`${ids}-t`}>
            At (Eastern time)
            <input
              id={`${ids}-t`}
              type="time"
              required
              className={cn(field, "tabular-nums")}
              value={time}
              onChange={(e) => setTime(e.target.value)}
            />
          </label>
        )}
      </div>
      {preset === "custom" && (
        <label className="flex flex-col gap-1 text-dense text-secondary" htmlFor={`${ids}-c`}>
          Cron (minute hour day month weekday, Eastern time)
          <input
            id={`${ids}-c`}
            className={cn(field, "font-mono")}
            spellCheck={false}
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
          />
        </label>
      )}
      <p className="text-dense" aria-live="polite">
        {update.error ? (
          <span className="text-down">{update.error.message}</span>
        ) : (
          <span className="text-secondary">{describeCron(cron)}</span>
        )}
      </p>
      <div className="flex flex-wrap justify-end gap-2">
        {schedule.default_cron && schedule.cron !== schedule.default_cron && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="mr-auto"
            disabled={update.isPending}
            onClick={() => update.mutate({ reset: true }, { onSuccess: onDone })}
          >
            Use default ({describeCron(schedule.default_cron)})
          </Button>
        )}
        <Button type="submit" size="sm" disabled={update.isPending || !cron}>
          {update.isPending ? "Saving…" : "Save"}
        </Button>
      </div>
    </form>
  );
}

function ChangeDialog({ schedule }: { schedule: ScheduleInfo }) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <Button size="sm" variant="ghost">
          Change
        </Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-canvas/70" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed top-1/2 left-1/2 z-50 flex w-[min(480px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col gap-3 rounded-modal border border-subtle bg-elevated p-4 shadow-elevated"
        >
          <div className="flex items-center justify-between">
            <Dialog.Title className="text-section font-semibold">
              When {schedule.label} syncs
            </Dialog.Title>
            <Dialog.Close
              aria-label="Close"
              className="grid size-7 place-items-center rounded-button text-tertiary hover:bg-hover"
            >
              <X aria-hidden className="size-4" />
            </Dialog.Close>
          </div>
          <ScheduleEditor schedule={schedule} onDone={() => setOpen(false)} />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function ScheduleRow({ schedule: s }: { schedule: ScheduleInfo }) {
  const run = useRunNow(s.kind);
  const toggle = useUpdateSchedule(s.kind);
  const last = s.last_run;
  const changed = s.cron !== s.default_cron;
  return (
    <li
      aria-label={s.label}
      className="flex flex-col gap-1.5 px-4 py-2 md:flex-row md:items-center md:gap-4"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-body font-medium">{s.label}</span>
        {s.note && <span className="text-dense text-tertiary">{s.note}</span>}
        <span className="text-dense text-secondary">
          {s.enabled ? describeCron(s.cron) : "Off: runs only when you start it"}
          {s.enabled && changed && <span className="text-tertiary"> · changed</span>}
          {s.enabled && s.next_run_at && (
            <span className="text-tertiary tabular-nums">
              {" "}
              · next {nextFormat.format(new Date(s.next_run_at))} ET
            </span>
          )}
        </span>
      </div>
      <div className="flex min-w-0 items-start gap-1.5 text-dense md:w-80">
        {last ? (
          <>
            <JobStateIcon job={last} className="mt-0.5" />
            <span className="min-w-0">
              <span className="sr-only">Last run {jobStateText(last)}: </span>
              {last.message || jobStateText(last)}
              <span className="text-tertiary tabular-nums">
                {" "}
                · {lastFormat.format(new Date(last.finished_at ?? last.started_at))} ET
              </span>
            </span>
          </>
        ) : (
          <span className="text-tertiary">Hasn't run yet</span>
        )}
      </div>
      <div className="-ml-2.5 flex flex-wrap gap-1 md:ml-0">
        <Button size="sm" variant="ghost" disabled={run.isPending} onClick={() => run.mutate()}>
          Run now
        </Button>
        <ChangeDialog schedule={s} />
        <Button
          size="sm"
          variant="ghost"
          disabled={toggle.isPending}
          onClick={() => toggle.mutate({ enabled: !s.enabled })}
        >
          {s.enabled ? "Turn off" : "Turn on"}
        </Button>
      </div>
      {(run.error ?? toggle.error) && (
        <p role="alert" className="text-dense text-down">
          {(run.error ?? toggle.error)?.message}
        </p>
      )}
    </li>
  );
}

/** Schedules: hidden while loading or when no job has one (the page has its own states). */
export function Schedules() {
  const { data, isError } = useSchedules();
  if (isError) return <p className="text-dense text-down">Couldn't load job schedules.</p>;
  if (!data?.length) return null;
  return (
    <section aria-label="Schedules" className="flex max-w-4xl flex-col gap-2">
      <h2 className="text-micro font-medium text-tertiary uppercase">Schedules</h2>
      <ul className="divide-y divide-(--border-subtle) rounded-card border border-subtle bg-surface">
        {data.map((s) => (
          <ScheduleRow key={s.kind} schedule={s} />
        ))}
      </ul>
      <p className="text-dense text-tertiary">
        Times are US Eastern. A daily run that fails is retried twice, 5 and 15 minutes later.
      </p>
    </section>
  );
}
