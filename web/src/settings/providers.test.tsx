// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { CapabilityRoute, ProviderInfo } from "../lib/api/use-providers";
import { routeTree } from "../routeTree.gen";
import { provider } from "../test-fixtures";
import { moveItem } from "./capabilities";
import { headlineBudget } from "./provider-table";

const at = "2026-11-22T10:00:00Z";

describe("helpers", () => {
  it("moves items with clamping", () => {
    expect(moveItem(["a", "b", "c"], 0, 2)).toEqual(["b", "c", "a"]);
    expect(moveItem(["a", "b", "c"], 2, -5)).toEqual(["c", "a", "b"]);
  });

  it("headlines today's budget, else the longest window", () => {
    const w = (window: string) => ({ window, limit: 10, used: 1, resets_at: at });
    expect(headlineBudget([w("minute"), w("day")])?.window).toBe("day");
    expect(headlineBudget([w("minute"), w("month")])?.window).toBe("month");
    expect(headlineBudget([w("second"), w("minute")])).toBeUndefined(); // pacing, not a budget
    expect(headlineBudget([])).toBeUndefined();
  });
});

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function renderPage(providers: ProviderInfo[], routes: CapabilityRoute[]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      const text = request.method === "GET" ? "" : await request.text();
      calls.push({ method: request.method, path, body: text ? JSON.parse(text) : null });
      const json = (body: unknown) =>
        new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
      if (path.endsWith("/providers")) return json({ data: providers, meta: {} });
      if (path.endsWith("/capabilities")) return json({ data: routes, meta: {} });
      const cfg = /providers\/(\w+)\/config$/.exec(path);
      if (cfg) {
        const p = providers.find((x) => x.id === cfg[1]);
        const enabled = (JSON.parse(text || "{}") as { enabled?: boolean }).enabled;
        return json({
          ...p,
          enabled: enabled ?? p?.enabled,
          health: enabled === false ? "off" : p?.health,
        });
      }
      if (/providers\/\w+\/test$/.test(path))
        return json({ ok: true, message: "Key accepted", latency_ms: 800, tested_at: at });
      if (path.includes("/priority")) return json([]);
      return json({ data: [], meta: {} });
    }),
  );
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: ["/settings/providers"] }),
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

const PROVIDERS = [
  provider("finnhub", {
    display_name: "Finnhub",
    state: "ready",
    health: "degraded",
    fields: [
      {
        name: "api_key",
        env_var: "FINNHUB_API_KEY",
        secret: true,
        required: true,
        source: "saved",
      },
    ],
    capabilities: [
      {
        capability: "quotes.snapshot",
        quality: 70,
        latency: "realtime",
        notes: "",
        restricted: false,
      },
      { capability: "bars.daily", quality: 50, latency: "eod", notes: "", restricted: false },
    ],
    budget: [
      { window: "second", limit: 30, used: 0, resets_at: at },
      { window: "day", limit: 250, used: 240, resets_at: at },
    ],
    last_error: { message: "No answer from Finnhub in time", outcome: "timeout", at },
  }),
  provider("tiingo", { display_name: "Tiingo", health: "off", state: "missing_config" }),
  provider("fmp", {
    display_name: "Financial Modeling Prep",
    state: "ready",
    health: "healthy",
    fields: [
      { name: "api_key", env_var: "FMP_API_KEY", secret: true, required: true, source: "env" },
    ],
  }),
];

const ROUTES: CapabilityRoute[] = [
  {
    capability: "bars.daily",
    providers: ["finnhub", "fmp"],
    custom: false,
    candidates: [
      { id: "finnhub", configured: true },
      { id: "tiingo", configured: false },
      { id: "fmp", configured: true },
    ],
  },
  {
    capability: "macro.series",
    providers: [],
    custom: false,
    candidates: [{ id: "fred", configured: false }],
  },
];

afterEach(() => vi.unstubAllGlobals());

describe("Settings › Providers", () => {
  it("shows status in words, budgets, last errors and env-managed keys", async () => {
    renderPage(PROVIDERS, ROUTES);
    const finnhub = await screen.findByRole("row", { name: /Finnhub/ });
    expect(within(finnhub).getByText("Degraded")).toBeInTheDocument();
    expect(within(finnhub).getByText("240 / 250 today")).toBeInTheDocument();
    expect(within(finnhub).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "96");
    expect(within(finnhub).getByText(/No answer from Finnhub in time/)).toBeInTheDocument();
    expect(within(finnhub).getByText("Daily prices")).toBeInTheDocument();

    // narrow screens get a card per provider with the same facts and actions
    const card = screen.getByRole("listitem", { name: "Finnhub" });
    expect(within(card).getByText("240 / 250 today")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Edit key" })).toBeInTheDocument();

    const tiingo = screen.getByRole("row", { name: /Tiingo/ });
    expect(within(tiingo).getByText("· No key")).toBeInTheDocument();
    expect(within(tiingo).getByRole("button", { name: "Test" })).toBeDisabled();
    expect(within(tiingo).queryByRole("button", { name: "Turn off" })).toBeNull(); // nothing to turn off

    const fmp = screen.getByRole("row", { name: /Financial Modeling Prep/ });
    expect(within(fmp).getByRole("button", { name: "Edit key" })).toBeDisabled();
    expect(within(fmp).queryByRole("button", { name: "Forget key" })).toBeNull();
  });

  it("tests, turns off and forgets keys", async () => {
    const calls = renderPage(PROVIDERS, ROUTES);
    const finnhub = await screen.findByRole("row", { name: /Finnhub/ });
    await userEvent.click(within(finnhub).getByRole("button", { name: "Test" }));
    expect(
      await within(finnhub).findByText(/Connected · 60 calls\/min · 0.8 s/),
    ).toBeInTheDocument();

    await userEvent.click(within(finnhub).getByRole("button", { name: "Turn off" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "PUT",
        path: "/api/v1/providers/finnhub/config",
        body: { enabled: false },
      }),
    );
    expect(await within(finnhub).findByRole("button", { name: "Turn on" })).toBeInTheDocument();

    await userEvent.click(within(finnhub).getByRole("button", { name: "Forget key" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asks first
    await userEvent.click(within(finnhub).getByRole("button", { name: "Forget saved key?" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "DELETE" && c.path.endsWith("/finnhub/config"))).toBe(
        true,
      ),
    );
  });

  it("opens the key editor in a dialog", async () => {
    renderPage(PROVIDERS, ROUTES);
    const finnhub = await screen.findByRole("row", { name: /Finnhub/ });
    await userEvent.click(within(finnhub).getByRole("button", { name: "Edit key" }));
    const dialog = await screen.findByRole("dialog", { name: "Finnhub" });
    expect(within(dialog).getByLabelText("API key")).toHaveAttribute(
      "placeholder",
      "Saved — paste to replace",
    );
  });

  it("reorders routing with the arrows and by dragging, and hides single-provider data", async () => {
    const calls = renderPage(PROVIDERS, ROUTES);
    const card = await screen.findByRole("region", { name: "Daily prices routing" });
    expect(screen.queryByRole("region", { name: "Macro series routing" })).toBeNull();
    expect(within(card).getByText("· not set up")).toBeInTheDocument();

    await userEvent.click(
      within(card).getByRole("button", {
        name: "Move Financial Modeling Prep up for Daily prices",
      }),
    );
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "PUT",
        path: "/api/v1/capabilities/bars.daily/priority",
        body: { providers: ["finnhub", "fmp", "tiingo"] },
      }),
    );

    const items = within(card).getAllByRole("listitem");
    const transfer = { setData: () => {}, effectAllowed: "" };
    fireEvent.dragStart(items[0] as HTMLElement, { dataTransfer: transfer });
    fireEvent.dragOver(items[2] as HTMLElement, { dataTransfer: transfer });
    fireEvent.drop(items[2] as HTMLElement, { dataTransfer: transfer });
    await waitFor(() => expect(calls.filter((c) => c.path.includes("/priority")).length).toBe(2));
  });
});
