// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { act, render, screen, waitFor, within } from "@testing-library/react";

import {
  type BootstrapItem,
  type JobInfo,
  applyToPlan,
  formatEta,
  upsertJob,
} from "../lib/api/use-jobs";
import { routeTree } from "../routeTree.gen";
import { type WebSocketStub, socketStubs } from "../test-setup";
import { jobDetail, jobProgress } from "./job-progress";

function job(over: Partial<JobInfo> = {}): JobInfo {
  return {
    id: "j1",
    kind: "sync_universe",
    label: "Universe",
    dataset: "universe",
    state: "running",
    done: 0,
    total: null,
    unit: "companies",
    message: "",
    created_at: "2026-11-22T10:00:00Z",
    started_at: "2026-11-22T10:00:01Z",
    finished_at: null,
    eta_seconds: null,
    next_run_at: null,
    ...over,
  };
}

describe("job helpers", () => {
  it("describes progress in plain words", () => {
    expect(jobDetail(job({ state: "queued" }))).toBe("Waiting to start");
    expect(jobDetail(job())).toBe("Starting…");
    expect(jobProgress(job())).toBeNull(); // indeterminate
    const running = job({ done: 1200, total: 10_000, eta_seconds: 130 });
    expect(jobDetail(running)).toBe("1,200 of 10,000 companies · about 2 min 10 s left");
    expect(jobProgress(running)).toBe(0.12);
    expect(jobDetail(job({ state: "succeeded", message: "10,000 companies" }))).toBe(
      "10,000 companies",
    );
    expect(jobProgress(job({ state: "succeeded" }))).toBe(1);
    expect(jobDetail(job({ state: "failed", message: "" }))).toBe("Failed");
  });

  it("formats ETAs", () => {
    expect([
      formatEta(null),
      formatEta(0.2),
      formatEta(59),
      formatEta(120),
      formatEta(3720),
    ]).toEqual([null, "1 s", "59 s", "2 min", "1 h 2 min"]);
  });

  it("keeps the server's order: active oldest first, then newest finished", () => {
    const a = job({ id: "a", state: "succeeded", finished_at: "2026-11-22T10:05:00Z" });
    const b = job({ id: "b", created_at: "2026-11-22T10:02:00Z" });
    const c = job({ id: "c", created_at: "2026-11-22T10:01:00Z", state: "queued" });
    let list = upsertJob([a], b);
    list = upsertJob(list, c);
    expect(list.map((j) => j.id)).toEqual(["c", "b", "a"]);
    list = upsertJob(list, { ...b, state: "failed", finished_at: "2026-11-22T10:06:00Z" });
    expect(list.map((j) => j.id)).toEqual(["c", "b", "a"]);
    expect(list[1]?.state).toBe("failed");
  });

  it("attaches updates to the matching checklist row", () => {
    const plan: BootstrapItem[] = [
      { dataset: "universe", label: "Universe", available: true, job: null },
      { dataset: "prices", label: "Prices", available: false, job: null },
    ];
    const updated = applyToPlan(plan, job({ done: 5 }));
    expect(updated[0]?.job?.done).toBe(5);
    expect(updated[1]?.job).toBeNull();
    const older = job({ id: "old", created_at: "2026-11-21T00:00:00Z" });
    expect(applyToPlan(updated, older)[0]?.job?.id).toBe("j1");
  });
});

// --- screens --------------------------------------------------------------------------------

function renderAt(path: string, routes: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const key = `${request.method} ${new URL(request.url).pathname}`;
      const body = routes[key] ?? { data: [], meta: {} };
      return new Response(JSON.stringify(body), {
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

const live = () => socketStubs.at(-1) as WebSocketStub;
afterEach(() => vi.unstubAllGlobals());

const PLAN: BootstrapItem[] = [
  { dataset: "universe", label: "Universe", available: true, job: job({ state: "queued" }) },
  { dataset: "prices", label: "Prices", available: false, job: null },
  { dataset: "fundamentals", label: "Fundamentals", available: false, job: null },
  { dataset: "news", label: "News", available: false, job: null },
  { dataset: "factors", label: "Factors", available: false, job: null },
  { dataset: "graph", label: "Graph", available: false, job: null },
];

describe("setup wizard first sync", () => {
  it("starts the sync, then follows it live over the jobs channel", async () => {
    const health = { data: { mode: "live", status: "ok", version: "1" }, meta: {} };
    renderAt("/setup?step=start", {
      "POST /api/v1/jobs/bootstrap": { data: PLAN, meta: {} },
      "GET /api/v1/jobs/bootstrap": { data: PLAN, meta: {} },
      "GET /api/v1/health": health,
    });
    const sync = await screen.findByRole("region", { name: "First sync" });
    expect(await within(sync).findByText("Waiting to start")).toBeInTheDocument();
    expect(within(sync).getAllByText("Syncs automatically in a later update")).toHaveLength(5);
    expect(screen.getByRole("button", { name: "Start exploring" })).toBeEnabled();

    act(() => live().open());
    expect(live().sent).toContainEqual({ op: "sub", ch: ["jobs"] });
    act(() =>
      live().receive({
        op: "msg",
        ch: "jobs",
        data: job({ done: 2500, total: 10_000, eta_seconds: 45 }),
      }),
    );
    const bar = within(sync).getByRole("progressbar", { name: "Universe sync" });
    await waitFor(() => expect(bar).toHaveAttribute("aria-valuenow", "25"));
    expect(screen.getByText(/About 45 s to go/)).toBeInTheDocument();
  });
});

describe("Jobs panel", () => {
  it("lists running and recent jobs", async () => {
    renderAt("/settings/jobs", {
      "GET /api/v1/jobs": {
        data: [
          job({ done: 10, total: 40 }),
          job({ id: "j0", label: "Prices", state: "failed", message: "Finnhub rejected the key",
                finished_at: "2026-11-22T09:00:00Z" }), // prettier-ignore
        ],
        meta: {},
      },
    });
    const running = await screen.findByRole("region", { name: "Running and queued" });
    expect(within(running).getByText("10 of 40 companies")).toBeInTheDocument();
    const recent = screen.getByRole("region", { name: "Recent" });
    expect(within(recent).getByText("Finnhub rejected the key")).toBeInTheDocument();
    expect(within(recent).getByText("— Failed")).toBeInTheDocument();
    // status bar shows the running job and links here
    expect(screen.getByRole("button", { name: /1 running/ })).toBeInTheDocument();
  });

  it("explains when nothing has run yet", async () => {
    renderAt("/settings/jobs", {});
    expect(await screen.findByText("No background jobs yet")).toBeInTheDocument();
  });
});
