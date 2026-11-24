// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { ScheduleInfo } from "../lib/api/use-schedules";
import { routeTree } from "../routeTree.gen";
import { clock, describeCron, fromPreset, toPreset } from "./cron";

describe("cron helpers", () => {
  it("describes common schedules in words", () => {
    expect(describeCron("0 6 * * *")).toBe("Daily at 6:00 AM ET");
    expect(describeCron("30 17 * * 1-5")).toBe("Weekdays at 5:30 PM ET");
    expect(describeCron("0 2 * * 0")).toBe("Sundays at 2:00 AM ET");
    expect(describeCron("*/10 * * * *")).toBe("Every 10 minutes");
    expect(describeCron("0 * * * *")).toBe("Every hour");
    expect(describeCron("5 * * * *")).toBe("Every hour at :05");
    expect(describeCron("0 6 1 * *")).toBe("Custom: 0 6 1 * *");
    expect(describeCron(null)).toBe("Only when you run it");
    expect(clock(0, 0)).toBe("12:00 AM");
    expect(clock(5, 12)).toBe("12:05 PM");
  });

  it("round-trips presets", () => {
    expect(toPreset("30 7 * * 1-5")).toEqual({ preset: "weekdays", time: "07:30" });
    expect(toPreset("*/15 * * * *").preset).toBe("every15");
    expect(toPreset("0 6 1 * *").preset).toBe("custom");
    expect(fromPreset("daily", "07:30", "")).toBe("30 7 * * *");
    expect(fromPreset("weekdays", "17:05", "")).toBe("5 17 * * 1-5");
    expect(fromPreset("hourly", "07:30", "")).toBe("0 * * * *");
    expect(fromPreset("custom", "", " 0 6 1 * * ")).toBe("0 6 1 * *");
  });
});

const universe: ScheduleInfo = {
  kind: "sync_universe",
  label: "Universe",
  dataset: "universe",
  cron: "0 6 * * *",
  default_cron: "0 6 * * *",
  enabled: true,
  next_run_at: "2026-11-24T11:00:00Z",
  last_run: {
    state: "succeeded",
    message: "10,284 companies · 3 renamed · from SEC EDGAR",
    started_at: "2026-11-23T11:00:00Z",
    finished_at: "2026-11-23T11:00:40Z",
  },
};

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function renderJobs(schedules: ScheduleInfo[]) {
  const calls: Call[] = [];
  let current = schedules;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      const text = request.method === "GET" ? "" : await request.text();
      calls.push({ method: request.method, path, body: text ? JSON.parse(text) : null });
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), {
          status,
          headers: { "Content-Type": "application/json" },
        });
      if (path.endsWith("/jobs/schedules")) return json({ data: current, meta: {} });
      if (request.method === "PUT") {
        const body = JSON.parse(text) as { cron?: string; enabled?: boolean; reset?: boolean };
        if (body.cron === "0 6 * *")
          return json(
            { detail: "Use five fields: minute hour day-of-month month day-of-week" },
            422,
          );
        const base = current[0] as ScheduleInfo;
        const updated: ScheduleInfo = {
          ...base,
          cron: body.reset ? base.default_cron : (body.cron ?? base.cron),
          enabled: body.enabled ?? base.enabled,
          next_run_at: body.enabled === false ? null : (base.next_run_at ?? null),
        };
        current = [updated];
        return json(updated);
      }
      if (request.method === "POST")
        return json({
          id: "j9",
          kind: "sync_universe",
          label: "Universe",
          dataset: "universe",
          state: "queued",
          done: 0,
          unit: "items",
          message: "",
          created_at: "2026-11-23T12:00:00Z",
        });
      return json({ data: [], meta: {} });
    }),
  );
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: ["/settings/jobs"] }),
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("Jobs › Schedules", () => {
  it("shows when each job runs and its last run", async () => {
    renderJobs([universe]);
    const row = await screen.findByRole("listitem", { name: "Universe" });
    expect(within(row).getByText(/Daily at 6:00 AM ET/)).toBeInTheDocument();
    expect(within(row).getByText(/· next Tue 6:00 AM ET/)).toBeInTheDocument(); // 11:00 UTC
    expect(within(row).getByText(/· Nov 23, 6:00 AM ET/)).toBeInTheDocument();
    expect(
      within(row).getByText(/10,284 companies · 3 renamed · from SEC EDGAR/),
    ).toBeInTheDocument();
    expect(within(row).getByText("Last run Done:")).toBeInTheDocument();
  });

  it("explains opt-in jobs that are off", async () => {
    renderJobs([
      {
        ...universe,
        kind: "sync_13f",
        label: "13F institutional holders",
        enabled: false,
        next_run_at: null,
        last_run: null,
        note: "Optional: downloads SEC's quarterly 13F data (about 100 MB per quarter, two kept).",
      },
    ]);
    const row = await screen.findByRole("listitem", { name: "13F institutional holders" });
    expect(within(row).getByText(/about 100 MB per quarter/)).toBeInTheDocument();
    expect(within(row).getByText("Off: runs only when you start it")).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Turn on" })).toBeInTheDocument();
  });

  it("runs now, changes the schedule, rejects bad crons and turns off", async () => {
    const calls = renderJobs([universe]);
    const row = await screen.findByRole("listitem", { name: "Universe" });
    await userEvent.click(within(row).getByRole("button", { name: "Run now" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/sync_universe/run"))).toBe(
        true,
      ),
    );

    await userEvent.click(within(row).getByRole("button", { name: "Change" }));
    let dialog = await screen.findByRole("dialog", { name: "When Universe syncs" });
    await userEvent.selectOptions(within(dialog).getByLabelText("Runs"), "weekdays");
    const at = within(dialog).getByLabelText("At (Eastern time)");
    await userEvent.clear(at);
    await userEvent.type(at, "07:30");
    expect(within(dialog).getByText("Weekdays at 7:30 AM ET")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "PUT",
        path: "/api/v1/jobs/schedules/sync_universe",
        body: { reset: false, cron: "30 7 * * 1-5" },
      }),
    );
    expect(await within(row).findByText(/Weekdays at 7:30 AM ET/)).toBeInTheDocument();
    expect(within(row).getByText("· changed")).toBeInTheDocument();

    await userEvent.click(within(row).getByRole("button", { name: "Change" }));
    dialog = await screen.findByRole("dialog", { name: "When Universe syncs" });
    await userEvent.selectOptions(within(dialog).getByLabelText("Runs"), "custom");
    const cron = within(dialog).getByLabelText(/^Cron/);
    await userEvent.clear(cron);
    await userEvent.type(cron, "0 6 * *");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(await within(dialog).findByText(/Use five fields/)).toBeInTheDocument();
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Use default (Daily at 6:00 AM ET)" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(within(row).queryByText("· changed")).toBeNull();

    await userEvent.click(within(row).getByRole("button", { name: "Turn off" }));
    expect(await within(row).findByText("Off: runs only when you start it")).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Turn on" })).toBeInTheDocument();
  });

  it("says when a job hasn't run yet", async () => {
    renderJobs([{ ...universe, last_run: null }]);
    const row = await screen.findByRole("listitem", { name: "Universe" });
    expect(within(row).getByText("Hasn't run yet")).toBeInTheDocument();
  });
});
