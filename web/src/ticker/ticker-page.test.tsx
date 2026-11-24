// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { fireEvent, render, screen, within } from "@testing-library/react";

import type { Security } from "../lib/api/use-security";
import { routeTree } from "../routeTree.gen";
import { barAt, formatStat, lastSessions, RANGES } from "./format";

const bar = (iso: string, c = 1) => ({ t: Date.parse(iso), o: c, h: c, l: c, c, v: 1 });

describe("ticker helpers", () => {
  it("formats stats by registry unit", () => {
    expect(formatStat(2.5e12, "usd")).toBe("$2.5T");
    expect(formatStat(31.24, "ratio")).toBe("31.2×");
    expect(formatStat(0.0044, "fraction")).toBe("0.44%");
    expect(formatStat(null, "ratio")).toBe("—");
  });

  it("keeps the latest New York sessions", () => {
    const bars = [
      bar("2026-11-19T15:00:00Z"),
      bar("2026-11-20T14:30:00Z"),
      bar("2026-11-20T20:59:00Z"),
      bar("2026-11-21T00:30:00Z"), // 19:30 ET on the 20th: same session day
    ];
    expect(lastSessions(bars, 1)).toHaveLength(3);
    expect(lastSessions(bars, 5)).toHaveLength(4);
  });

  it("finds the bar containing a date and computes range starts", () => {
    const weeks = [bar("2026-01-05T00:00:00Z"), bar("2026-01-12T00:00:00Z")];
    expect(barAt(weeks, Date.parse("2026-01-08T00:00:00Z"))).toBe(0);
    expect(barAt(weeks, Date.parse("2026-01-01T00:00:00Z"))).toBe(-1);
    const today = new Date("2026-11-23T12:00:00Z");
    const from = Object.fromEntries(RANGES.map((r) => [r.id, r.from(today)]));
    expect(from).toMatchObject({ "1M": "2026-10-23", YTD: "2026-01-01", "5Y": "2021-11-23" });
  });
});

const AAPL: Security = {
  symbol: "AAPL",
  name: "Apple Inc.",
  exchange: "Nasdaq",
  type: null,
  active: true,
  sector: "Technology",
  industry: "Computers, Devices & Storage",
  cik: "0000320193",
  country: "US",
  description: "Designs phones.",
  profile_provider: "demo",
  key_stats: {
    as_of: "2026-11-20",
    price: 285.14,
    stats: [
      { id: "market_cap", value: 4.14e12 },
      { id: "pe_ttm", value: 31.75 },
      { id: "beta_2y", value: null },
    ],
  },
};

function renderAt(path: string, security: Security | null) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), {
          status,
          headers: { "Content-Type": "application/json" },
        });
      if (url.pathname.startsWith("/api/v1/securities/"))
        return security
          ? json({ data: security, meta: { delayed: false, missing_capabilities: [] } })
          : json({ detail: "unknown" }, 404);
      if (url.pathname === "/api/v1/metrics")
        return json({
          data: [
            {
              id: "market_cap",
              version: 1,
              label: "Market cap",
              unit: "usd",
              formula: "close × shares",
              description: "Equity value.",
            },
            {
              id: "pe_ttm",
              version: 1,
              label: "P/E (TTM)",
              unit: "ratio",
              formula: "close / EPS",
              description: "Price over earnings.",
            },
          ],
          meta: {},
        });
      return json({ data: [], meta: { delayed: false } });
    }),
  );
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

afterEach(() => vi.unstubAllGlobals());

describe("Ticker page", () => {
  it("shows the header, key stats with registry labels, and profile", async () => {
    renderAt("/t/aapl", AAPL);
    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("AAPL");
    expect(heading).toHaveTextContent("Apple Inc.");
    const stats = screen.getByRole("region", { name: "Key stats" });
    expect(await within(stats).findByText("P/E (TTM)")).toBeInTheDocument();
    expect(within(stats).getByText("31.8×")).toBeInTheDocument();
    expect(within(stats).getByText("$4.14T")).toBeInTheDocument();
    expect(screen.getByText("Designs phones.")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
  });

  it("switches tabs by click and with ] / [", async () => {
    const router = renderAt("/t/AAPL", AAPL);
    fireEvent.click(await screen.findByRole("tab", { name: "Financials" }));
    expect(await screen.findByText(/Financials arrives in/)).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ tab: "financials" });
    fireEvent.keyDown(window, { key: "]" });
    expect(await screen.findByText(/Valuation arrives in/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "[" });
    fireEvent.keyDown(window, { key: "[" });
    fireEvent.keyDown(window, { key: "[" }); // valuation → financials → chart → overview
    expect(await screen.findByRole("region", { name: "AAPL price chart" })).toBeInTheDocument();
    expect(router.state.location.search).toEqual({});
  });

  it("says so when no provider lists the symbol", async () => {
    renderAt("/t/ZZZZQ", null);
    expect(await screen.findByText("No security called ZZZZQ")).toBeInTheDocument();
  });

  it("flags a delisted security", async () => {
    renderAt("/t/OLD", { ...AAPL, symbol: "OLD", active: false, delisted_at: "2024-05-01" });
    expect(await screen.findByRole("status")).toHaveTextContent("Delisted on 2024-05-01");
  });
});
