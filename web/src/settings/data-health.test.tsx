// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { DatasetHealth } from "../lib/api/use-datasets";
import { applyJob } from "../lib/api/use-datasets";
import type { JobInfo } from "../lib/api/use-jobs";
import { routeTree } from "../routeTree.gen";
import { socketStubs } from "../test-setup";
import { provider } from "../test-fixtures";
import { maxAgeText, relativeTime } from "./dataset-card";

const NOW = Date.parse("2026-11-23T15:00:00Z");

function dataset(id: string, over: Partial<DatasetHealth> = {}): DatasetHealth {
  return {
    id,
    label: id,
    description: `${id} rows`,
    rows: 0,
    latest: null,
    max_age_hours: 96,
    providers: [],
    checks: [],
    status: "demo",
    sync_available: false,
    job: null,
    ...over,
  };
}

function job(over: Partial<JobInfo> = {}): JobInfo {
  return {
    id: "j1",
    kind: "sync_bars",
    label: "Daily prices",
    dataset: "prices",
    state: "running",
    done: 120,
    total: 500,
    unit: "symbols",
    message: "",
    eta_seconds: 90,
    created_at: "2026-11-23T14:59:00Z",
    started_at: "2026-11-23T14:59:00Z",
    finished_at: null,
    ...over,
  } as JobInfo;
}

describe("helpers", () => {
  it("formats ages", () => {
    expect(relativeTime("2026-11-21T15:00:00Z", NOW)).toBe("2 days ago");
    expect(relativeTime("2026-11-23T14:30:00Z", NOW)).toBe("30 minutes ago");
    expect(maxAgeText(96)).toBe("within 4 days");
    expect(maxAgeText(12)).toBe("within 12 hours");
  });

  it("attaches the newest job to its dataset", () => {
    const list = [dataset("prices"), dataset("news")];
    const out = applyJob(list, job());
    expect(out[0]?.job?.id).toBe("j1");
    expect(out[1]?.job).toBeNull();
    const older = job({ id: "j0", created_at: "2026-11-22T00:00:00Z" });
    expect(applyJob(out, older)[0]?.job?.id).toBe("j1");
  });
});

function renderPage(datasets: DatasetHealth[]) {
  const posts: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), {
          status,
          headers: { "Content-Type": "application/json" },
        });
      if (request.method === "POST") {
        posts.push(path);
        return json(job());
      }
      if (path.endsWith("/datasets")) return json({ data: datasets, meta: {} });
      if (path.endsWith("/providers"))
        return json({ data: [provider("tiingo", { display_name: "Tiingo" })], meta: {} });
      return json({ data: [], meta: {} });
    }),
  );
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: ["/settings/data-health"] }),
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return posts;
}

afterEach(() => vi.unstubAllGlobals());

describe("Settings › Data health", () => {
  it("explains demo mode and keeps Sync now off until a job exists", async () => {
    renderPage([
      dataset("prices", { label: "Daily prices" }),
      dataset("graph", { label: "Graph" }),
    ]);
    expect(await screen.findByText(/You're on demo data/)).toBeInTheDocument();
    expect(screen.getByLabelText("Summary")).toHaveTextContent("2 demo data");
    const card = screen.getByRole("listitem", { name: "Daily prices" });
    expect(within(card).queryByRole("button", { name: "Sync now" })).toBeNull();
    expect(screen.getByText(/get their\s+sync jobs in upcoming updates/)).toBeInTheDocument();
  });

  it("shows rows, providers, failed checks, and syncs with live progress", async () => {
    const posts = renderPage([
      dataset("prices", {
        label: "Daily prices",
        status: "failing",
        rows: 12_400,
        latest: "2026-11-22T00:00:00Z",
        providers: [
          { provider: "tiingo", rows: 12_000 },
          { provider: "polygon", rows: 400 },
        ],
        checks: [{ id: "bar_shape", label: "Bars with high below low", failed: 3 }],
        sync_available: true,
      }),
      dataset("graph", {
        label: "Graph",
        status: "ok",
        rows: 10,
        max_age_hours: null,
        checks: [{ id: "no_evidence", label: "Relationships without cited evidence", failed: 0 }],
      }),
    ]);
    const prices = await screen.findByRole("listitem", { name: "Daily prices" });
    expect(screen.queryByText(/You're on demo data/)).toBeNull();
    expect(within(prices).getByText("Failing checks")).toBeInTheDocument();
    expect(within(prices).getByText("12,400")).toBeInTheDocument();
    expect(await within(prices).findByText("Tiingo")).toBeInTheDocument();
    expect(within(prices).getByText("polygon")).toBeInTheDocument(); // unknown id falls back
    expect(within(prices).getByRole("list", { name: "Checks" })).toHaveTextContent(
      "3 · Bars with high below low",
    );
    const graph = screen.getByRole("listitem", { name: "Graph" });
    expect(within(graph).getByText("No schedule")).toBeInTheDocument();
    expect(within(graph).getByText("No relationships without cited evidence")).toBeInTheDocument();

    await userEvent.click(within(prices).getByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(posts).toEqual(["/api/v1/datasets/prices/sync"]));
    expect(await within(prices).findByRole("button", { name: "Syncing…" })).toBeDisabled();
    expect(within(prices).getByText(/120 of 500 symbols/)).toBeInTheDocument();

    // progress over the shared socket
    const socket = socketStubs.at(-1);
    act(() => socket?.open());
    act(() => socket?.receive({ op: "msg", ch: "jobs", data: job({ done: 400 }) }));
    expect(await within(prices).findByText(/400 of 500 symbols/)).toBeInTheDocument();
  });

  it("shows an error state when the server is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("nope", { status: 500 })),
    );
    const router = createRouter({
      routeTree,
      history: createMemoryHistory({ initialEntries: ["/settings/data-health"] }),
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    );
    expect(
      await screen.findByText("Couldn't reach the Cerno server.", {}, { timeout: 4000 }),
    ).toBeInTheDocument();
  });
});
