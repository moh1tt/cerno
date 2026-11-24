// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import type { Security, Snapshot } from "../lib/api/use-security";
import { mergeQuote } from "../lib/live/bars";
import { canonical, cleanIndicators, cleanSymbols, indicatorLabel } from "./chart-settings";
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

const SNAPSHOT: Snapshot = {
  symbol: "AAPL",
  as_of: "2026-11-20",
  insights: [
    {
      id: "vs_benchmark",
      category: "performance",
      tone: "positive",
      text: "Up 24.0% over 12 months with dividends, 9.0 points ahead of SPY",
      score: 0.26,
      evidence: {
        tab: "chart",
        indicators: [],
        compare: ["SPY"],
        range: "1Y",
        metric: "return_1y",
      },
      values: { return: 0.24, benchmark_return: 0.15 },
    },
    {
      id: "sma200_streak",
      category: "trend",
      tone: "negative",
      text: "4.1% below its 200-day average, below it for 12 sessions straight",
      score: 0.2,
      evidence: {
        tab: "chart",
        indicators: ["sma:50", "sma:200"],
        compare: [],
        range: "1Y",
        metric: "sma",
      },
      values: { gap: -0.041, streak: 12 },
    },
  ],
};

const cell = (value: number, restated = false) => ({
  value,
  filed_at: "2025-11-01T03:59:59Z",
  first_filed_at: restated ? "2024-11-01T03:59:59Z" : "2025-11-01T03:59:59Z",
  accession: "0000320193-25-000079",
  form: "10-K",
  source: "us-gaap:Revenues",
  provider: "sec_edgar",
  restated,
  derived: false,
});

const FUNDAMENTALS = {
  symbol: "AAPL",
  issuer_id: "iss_1",
  statement: "income",
  period: "annual",
  basis: "latest",
  as_of: "2026-11-24T00:00:00Z",
  periods: [
    { end: "2025-09-27", start: "2024-09-29" },
    { end: "2024-09-28", start: "2023-10-01" },
  ],
  rows: [
    {
      item: "revenue",
      label: "Revenue",
      unit: "USD",
      note: null,
      values: [cell(416e9), cell(391e9, true)],
      yoy: [0.064, null],
      common_size: [1, 1],
    },
    {
      item: "gross_profit",
      label: "Gross profit",
      unit: "USD",
      note: null,
      values: [cell(195e9), cell(180.7e9)],
      yoy: [0.079, null],
      common_size: [0.469, 0.462],
    },
  ],
  shares_outstanding: [],
};

const weeks = (n: number, value: (i: number) => number) =>
  Array.from({ length: n }, (_, i) => {
    const d = new Date(Date.UTC(2021, 0, 1 + 7 * i));
    const v = value(i);
    return { date: d.toISOString().slice(0, 10), value: v, mean: 30, upper: 34, lower: 26 };
  });

const VALUATION = {
  symbol: "AAPL",
  as_of: "2026-11-20",
  price: 100,
  market_cap: 1000,
  enterprise_value: 1100,
  history_from: "2010-01-04",
  multiples: [
    {
      id: "pe_hist",
      points: weeks(260, (i) => 20 + i / 13),
      current: 40,
      percentile_5y: 0.97,
      percentile_10y: 0.98,
    },
    {
      id: "ev_ebitda",
      points: weeks(260, () => 22),
      current: 22,
      percentile_5y: 0.5,
      percentile_10y: 0.5,
    },
    {
      id: "ev_sales",
      points: weeks(260, () => 8),
      current: 8,
      percentile_5y: 0.5,
      percentile_10y: 0.5,
    },
    {
      id: "p_fcf",
      points: weeks(260, () => 30),
      current: 30,
      percentile_5y: 0.5,
      percentile_10y: 0.5,
    },
  ],
  dcf: {
    revenue: 1000,
    fcff: 180,
    margin: 0.18,
    growth: 0.12,
    growth_source: "history",
    growth_5y: 0.1,
    debt: 150,
    cash: 300,
    shares: 50,
    beta: 1.1,
    risk_free: 0.0425,
    risk_free_source: "default",
    erp: 0.05,
    cost_of_debt: 0.05,
    tax_rate: 0.2,
    wacc: 0.09,
    terminal_growth: 0.025,
    implied_growth: 0.05,
  },
};

const TEN_K = {
  accession: "0000320193-25-000079",
  form: "10-K",
  group: "annual",
  filed_at: "2025-10-31T10:01:00Z",
  period_of_report: "2025-09-27",
  url: "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
  description: "10-K",
};
const PRIOR_10K = {
  ...TEN_K,
  accession: "0000320193-24-000123",
  filed_at: "2024-11-01T10:01:00Z",
  period_of_report: "2024-09-28",
};
const EIGHT_K = {
  ...TEN_K,
  accession: "0000320193-25-000071",
  form: "8-K",
  group: "current",
  filed_at: "2025-10-30T20:30:00Z",
  period_of_report: null,
  description: "Results of operations",
};
const DOCUMENT = {
  filing: TEN_K,
  sections: [
    { id: "cover", label: "Cover", text: "Apple Inc.\nFORM 10-K" },
    { id: "1", label: "Item 1 · Business", text: "Item 1. Business\nThe Company designs phones." },
    {
      id: "1A",
      label: "Item 1A · Risk Factors",
      text: "Item 1A. Risk Factors\nSupply Chain Risks\nWe rely on suppliers in Asia.",
    },
    { id: "7", label: "Item 7 · Management's Discussion and Analysis", text: "Revenue grew." },
  ],
  risk_section: "1A",
  diff_against: PRIOR_10K,
};
const RISK_DIFF = {
  filing: TEN_K,
  prior: PRIOR_10K,
  paragraphs: [
    [{ text: "Supply Chain Risks", status: "same", prior: null }],
    [
      { text: "We rely on suppliers in Asia.", status: "same", prior: null },
      { text: "Tariffs rose in fiscal 2025.", status: "edited", prior: "Tariffs rose in 2024." },
      { text: "AI rules could limit new products.", status: "added", prior: null },
    ],
  ],
  removed: ["Export controls could restrict our sales."],
  added: 1,
  edited: 1,
  removed_count: 1,
  unchanged: 2,
};

const MONTHS = Array.from({ length: 12 }, (_, i) => ({
  month: `2026-${String(i + 1).padStart(2, "0")}-01`,
  bought: i === 10 ? 150_000 : 0,
  sold: i === 11 ? 2_000_000 : 0,
  net: i === 10 ? 150_000 : i === 11 ? -2_000_000 : 0,
}));
const trade = (over: Record<string, unknown>) => ({
  insider_name: "Jane Doe",
  title: "Director",
  transaction_date: "2026-11-02",
  code: "P",
  code_label: "Open-market buy",
  side: "buy",
  shares: 1_000,
  price: 50,
  value: 50_000,
  shares_after: 10_000,
  filed_at: "2026-11-03T21:00:00Z",
  accession: "0001140361-26-000001",
  ...over,
});
const INSIDERS = {
  symbol: "AAPL",
  as_of: "2026-12-01T00:00:00Z",
  transactions: [
    trade({
      insider_name: "Tim Cook",
      title: "CEO",
      transaction_date: "2026-12-01",
      code: "S",
      code_label: "Open-market sale",
      side: "sell",
      shares: -40_000,
      value: 2_000_000,
    }),
    trade({
      insider_name: "Ann Lee",
      code: "M",
      code_label: "Option exercise",
      side: "other",
      price: null,
      value: null,
    }),
    trade({}),
  ],
  covered_from: "2026-11-02",
  monthly: MONTHS,
  net_value_12m: -1_850_000,
  clusters: [{ start: "2026-11-01", end: "2026-11-20", insiders: ["A", "B", "Jane Doe"] }],
};
const holder = (over: Record<string, unknown>) => ({
  filer_cik: "1",
  filer_name: "Synthetic Capital LLC",
  shares: 1_000_000,
  value_usd: 200_000_000,
  change: 0,
  change_pct: 0,
  status: "unchanged",
  ...over,
});
const INSTITUTIONS = {
  symbol: "AAPL",
  as_of: "2026-12-01T00:00:00Z",
  period: "2026-09-30",
  previous_period: "2026-06-30",
  holders: [
    holder({ change: 250_000, change_pct: 0.25, status: "added" }),
    holder({
      filer_cik: "2",
      filer_name: "Example Advisors LP",
      shares: 400_000,
      change: 400_000,
      change_pct: null,
      status: "new",
    }),
    holder({
      filer_cik: "3",
      filer_name: "Quiet Pension Fund",
      shares: 100_000,
      change: 0,
      change_pct: null,
      status: "unreported",
    }),
  ],
  holder_count: 3,
  new_count: 1,
  sold_out_count: 3,
  trend: [
    { period: "2026-06-30", holders: 4, shares: 900_000, ownership: 0.612 },
    { period: "2026-09-30", holders: 2, shares: 1_400_000, ownership: 0.634 },
  ],
  matched: true,
  pending_cusips: 0,
  datasets: ["13F filings 2026-09-01 to 2026-11-30"],
};
const NO_INSTITUTIONS = {
  ...INSTITUTIONS,
  period: null,
  previous_period: null,
  holders: [],
  holder_count: 0,
  new_count: 0,
  sold_out_count: 0,
  trend: [],
  matched: false,
  datasets: [],
};

function renderAt(
  path: string,
  security: Security | null,
  documents = true,
  insiders: boolean = true,
  holders: boolean = false,
) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), {
          status,
          headers: { "Content-Type": "application/json" },
        });
      if (url.pathname.endsWith("/institutions"))
        return json({
          data: holders ? INSTITUTIONS : NO_INSTITUTIONS,
          meta: {
            delayed: false,
            provider: holders ? "sec_edgar" : null,
            fetched_at: holders ? "2026-12-01T12:00:00Z" : null,
            missing_capabilities: holders ? [] : ["ownership.institutions"],
          },
        });
      if (url.pathname.startsWith("/api/v1/ownership/"))
        return json({
          data: insiders
            ? INSIDERS
            : { ...INSIDERS, transactions: [], clusters: [], covered_from: null, net_value_12m: 0 },
          meta: {
            delayed: false,
            provider: insiders ? "sec_edgar" : null,
            fetched_at: insiders ? "2026-12-01T12:00:00Z" : null,
            missing_capabilities: insiders ? [] : ["ownership.insiders"],
          },
        });
      if (url.pathname.endsWith("/risk-diff"))
        return json({ data: RISK_DIFF, meta: { delayed: false, missing_capabilities: [] } });
      if (/^\/api\/v1\/filings\/[^/]+\/[^/]+$/.test(url.pathname))
        return json({
          data: documents ? DOCUMENT : null,
          meta: {
            delayed: false,
            missing_capabilities: documents ? [] : ["filings.document"],
          },
        });
      if (url.pathname.startsWith("/api/v1/filings/"))
        return json({
          data: { symbol: "AAPL", filings: [TEN_K, EIGHT_K, PRIOR_10K] },
          meta: {
            delayed: false,
            provider: "sec_edgar",
            fetched_at: "2025-11-01T12:00:00Z",
            missing_capabilities: documents ? [] : ["filings.document"],
          },
        });
      if (url.pathname.startsWith("/api/v1/valuation/"))
        return json({
          data: VALUATION,
          meta: { delayed: false, missing_capabilities: ["macro.series"] },
        });
      if (url.pathname.startsWith("/api/v1/fundamentals/"))
        return json({
          data: FUNDAMENTALS,
          meta: { delayed: false, missing_capabilities: [], provider: "sec_edgar" },
        });
      if (url.pathname.endsWith("/snapshot"))
        return json({ data: SNAPSHOT, meta: { delayed: false, missing_capabilities: [] } });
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
    expect(
      await screen.findByRole("region", { name: "AAPL financial statements" }),
    ).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ tab: "financials" });
    fireEvent.keyDown(window, { key: "]" });
    expect(await screen.findByRole("region", { name: "Valuation multiples" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "[" });
    fireEvent.keyDown(window, { key: "[" });
    fireEvent.keyDown(window, { key: "[" }); // valuation → financials → chart → overview
    expect(await screen.findByRole("region", { name: "AAPL price chart" })).toBeInTheDocument();
    expect(router.state.location.search).toEqual({});
  });

  it("shows financial statements with YoY, common size, row chart and export", async () => {
    const router = renderAt("/t/AAPL?tab=financials", AAPL);
    const section = await screen.findByRole("region", { name: "AAPL financial statements" });
    expect(await within(section).findByText("$416B")).toBeInTheDocument();
    expect(within(section).getByText("FY 2025")).toBeInTheDocument();
    expect(within(section).getByLabelText("restated")).toBeInTheDocument();
    const csv = within(section).getByRole("link", { name: "CSV" });
    expect(csv.getAttribute("href")).toContain("/api/v1/fundamentals/AAPL/export?");
    expect(csv.getAttribute("href")).toContain("format=csv");

    fireEvent.click(within(section).getByRole("button", { name: "Common size" }));
    expect(await within(section).findByText("46.9%")).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ tab: "financials", cs: true });

    fireEvent.click(within(section).getByText("Gross profit"));
    expect(
      await within(section).findByRole("img", { name: /Gross profit by year/ }),
    ).toBeInTheDocument();
    expect(router.state.location.search).toMatchObject({ row: "gross_profit" });
    fireEvent.click(within(section).getByRole("radio", { name: "Quarterly" }));
    expect(router.state.location.search).toMatchObject({ per: "quarterly", row: "gross_profit" });
  });

  it("shows multiples with percentiles and an interactive DCF that is saved per symbol", async () => {
    localStorage.removeItem("cerno.dcf");
    renderAt("/t/AAPL?tab=valuation", AAPL);
    const multiples = await screen.findByRole("region", { name: "Valuation multiples" });
    const pe = within(multiples).getByRole("article", { name: "P/E" });
    expect(within(pe).getByText("40.0×")).toBeInTheDocument();
    expect(within(pe).getByText("97th percentile · 5Y")).toBeInTheDocument();

    // Defaults: the dcf-cases.json case 0 inputs give $99.63 a share (Python fixture).
    const result = screen.getByRole("region", { name: "DCF result" });
    // The headline and the grid's centre cell (current WACC and terminal growth).
    expect(within(result).getAllByText("$99.63")).toHaveLength(2);
    const growth = screen.getByRole("slider", { name: "Revenue growth, years 1–5" });
    expect(growth).toHaveAttribute("aria-valuetext", "12.0%");
    growth.focus();
    fireEvent.keyDown(growth, { key: "ArrowRight" });
    await waitFor(() => expect(growth).toHaveAttribute("aria-valuetext", "12.3%"));
    expect(within(result).queryAllByText("$99.63")).toHaveLength(0);
    expect(
      JSON.parse(localStorage.getItem("cerno.dcf") ?? "{}").state.bySymbol.AAPL.growth,
    ).toBeCloseTo(0.1225);

    const reverse = screen.getByRole("region", { name: "Reverse DCF" });
    expect(within(reverse).getByText(/the market prices in/)).toBeInTheDocument();
    expect(screen.getByText("Consensus (needs an estimates provider)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(await within(result).findAllByText("$99.63")).toHaveLength(2);
  });

  it("lists filings by type and reads a 10-K's sections and risk-factor changes", async () => {
    const router = renderAt("/t/AAPL?tab=filings", AAPL);
    const list = await screen.findByRole("region", { name: "AAPL SEC filings" });
    expect(within(list).getAllByRole("button")).toHaveLength(3);
    fireEvent.click(screen.getByRole("radio", { name: /8-K/ }));
    await waitFor(() => expect(within(list).getAllByRole("button")).toHaveLength(1));
    expect(router.state.location.search).toEqual({ tab: "filings", fg: "current" });
    fireEvent.click(screen.getByRole("radio", { name: /Annual/ }));
    fireEvent.click(await within(list).findByRole("button", { name: /Oct 31, 2025/ }));

    expect(await screen.findByText("We rely on suppliers in Asia.")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Section" })).toHaveValue("1A");
    expect(screen.getByRole("link", { name: /Open on sec.gov/ })).toHaveAttribute(
      "href",
      TEN_K.url,
    );
    fireEvent.click(screen.getByRole("button", { name: "MD&A" }));
    expect(await screen.findByText("Revenue grew.")).toBeInTheDocument();
    expect(router.state.location.search).toMatchObject({ acc: TEN_K.accession, sec: "7" });
    expect(screen.queryByRole("button", { name: "Changes vs prior 10-K" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Risk factors" }));
    fireEvent.click(await screen.findByRole("button", { name: "Changes vs prior 10-K" }));
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("+1 added, ~1 edited, −1 removed sentences; 2 unchanged");
    expect(screen.getByText("Added:", { exact: false })).toHaveClass("sr-only");
    expect(screen.getByText(/previously: Tariffs rose in 2024/)).toBeInTheDocument();
    const removed = screen.getByRole("region", { name: "Removed sentences" });
    expect(removed).toHaveTextContent("Export controls could restrict our sales.");
    expect(screen.getByText("⋯ 1 unchanged paragraph")).toBeInTheDocument();
    expect(router.state.location.search).toMatchObject({ sec: "1A", diff: true });
  });

  it("keeps the filing list but gates the reader without a document provider", async () => {
    renderAt(`/t/AAPL?tab=filings&acc=${TEN_K.accession}`, AAPL, false);
    expect(await screen.findByRole("region", { name: "Data source needed" })).toHaveTextContent(
      "SEC EDGAR",
    );
    expect(screen.getByRole("link", { name: /Open on sec.gov/ })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "AAPL SEC filings" })).toBeInTheDocument();
  });

  it("shows insider trades with net buying, a cluster flag and the 13F gate", async () => {
    renderAt("/t/AAPL?tab=ownership", AAPL);
    const section = await screen.findByRole("region", { name: "Insider transactions" });
    expect(await within(section).findByText("−$1.9M")).toBeInTheDocument();
    expect(within(section).getByText("net sold", { exact: false })).toHaveClass("sr-only");
    expect(within(section).getByRole("status")).toHaveTextContent(
      "Cluster buy: 3 insiders, Nov 1, 2026 – Nov 20, 2026",
    );
    const table = within(section).getByRole("table", {
      name: "Insider transactions, newest first",
    });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(within(table).getByText("−40,000")).toBeInTheDocument();
    fireEvent.click(within(section).getByRole("button", { name: "Buys and sales only" }));
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(3));
    expect(within(table).queryByText("Option exercise")).toBeNull();
    expect(within(section).getByText(/Covers trades since Nov 2, 2026/)).toBeInTheDocument();
    const inst = screen.getByRole("region", { name: "Institutional holders" });
    expect(
      await within(inst).findByRole("region", { name: "Data source needed" }),
    ).toHaveTextContent("13F institutional holders");
    expect(within(inst).getByRole("button", { name: "Open Settings → Jobs" })).toBeInTheDocument();
  });

  it("shows top 13F holders with changes and the ownership trend", async () => {
    renderAt("/t/AAPL?tab=ownership", AAPL, true, true, true);
    const inst = await screen.findByRole("region", { name: "Institutional holders" });
    expect(
      await within(inst).findByText("Q3 2026 · quarter ended Sep 30, 2026"),
    ).toBeInTheDocument();
    expect(within(inst).getAllByText("63.4%")).toHaveLength(2); // headline and trend table
    expect(within(inst).getByText("pts vs Q2 2026")).toBeInTheDocument();
    expect(within(inst).getByText("3 sold out")).toBeInTheDocument();
    const table = within(inst).getByRole("table", { name: /Top 3 institutional holders/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Synthetic Capital LLC");
    expect(rows[1]).toHaveTextContent("+250,000");
    expect(rows[1]).toHaveTextContent("+25.0%");
    expect(within(rows[2] as HTMLElement).getByText("New")).toBeInTheDocument();
    expect(within(rows[3] as HTMLElement).getByText("No prior report")).toBeInTheDocument();
    expect(within(inst).getByRole("table", { name: "Ownership by quarter" })).toBeInTheDocument();
  });

  it("gates insider trades without a Form 4 provider", async () => {
    renderAt("/t/AAPL?tab=ownership", AAPL, true, false);
    const section = await screen.findByRole("region", { name: "Insider transactions" });
    const gate = await within(section).findByRole("region", { name: "Data source needed" });
    expect(gate).toHaveTextContent("SEC EDGAR");
    expect(gate).toHaveTextContent("Finnhub");
  });

  it("shows Snapshot insights with tone icons and opens their evidence on the chart", async () => {
    const router = renderAt("/t/AAPL", AAPL);
    const card = await screen.findByRole("region", { name: "Cerno Snapshot" });
    expect(await within(card).findByText(/9.0 points ahead of SPY/)).toBeInTheDocument();
    expect(within(card).getByLabelText("Positive")).toBeInTheDocument();
    expect(within(card).getByLabelText("Negative")).toBeInTheDocument();
    fireEvent.click(within(card).getAllByRole("button", { name: /Chart/ })[1] as HTMLElement);
    expect(await screen.findByRole("region", { name: "AAPL chart" })).toBeInTheDocument();
    expect(router.state.location.search).toMatchObject({
      tab: "chart",
      tf: "1d",
      ind: "sma:50,sma:200",
      win: 12,
    });
  });

  it("keeps the chart setup in the URL: interval keys, indicators, compare", async () => {
    localStorage.clear();
    const router = renderAt("/t/AAPL?tab=chart&ind=bb,rsi:9&cmp=spy,aapl,qqq", AAPL);
    const chart = await screen.findByRole("region", { name: "AAPL chart" });
    const overlays = within(chart).getByRole("list", { name: "Chart overlays" });
    expect(within(overlays).getByText("Bollinger 20, 2")).toBeInTheDocument();
    expect(within(overlays).getByText("RSI 9")).toBeInTheDocument();
    expect(within(overlays).getByText("SPY")).toBeInTheDocument();
    expect(within(overlays).queryByText("AAPL")).not.toBeInTheDocument(); // not against itself
    fireEvent.keyDown(window, { key: "6" });
    expect(router.state.location.search).toMatchObject({ tab: "chart", tf: "1w" });
    fireEvent.click(within(overlays).getByRole("button", { name: "Remove RSI 9" }));
    expect(router.state.location.search).toMatchObject({ ind: "bb:20:2" });
    const input = within(chart).getByLabelText("Compare with");
    fireEvent.change(input, { target: { value: "msft" } });
    fireEvent.submit(input);
    expect(router.state.location.search).toMatchObject({ cmp: "SPY,QQQ,MSFT" });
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

describe("chart helpers", () => {
  it("canonicalizes indicator specs like the server", () => {
    expect(canonical("BB")).toBe("bb:20:2");
    expect(canonical("sma:050")).toBe("sma:50");
    expect(canonical("macd::30")).toBe("macd:12:30:9");
    expect(canonical("nope")).toBeUndefined();
    expect(canonical("rsi:x")).toBeUndefined();
    expect(
      cleanIndicators(["sma:50", "SMA:50", "ema", "obv", "atr", "rsi", "macd", "vwap"]),
    ).toEqual(["sma:50", "ema:20", "obv", "atr:14", "rsi:14", "macd:12:26:9"]);
    expect(indicatorLabel("bb:20:2")).toBe("Bollinger 20, 2");
    expect(cleanSymbols(["spy", "aapl", "x y", "QQQ", "spy"], "AAPL")).toEqual(["SPY", "QQQ"]);
  });

  it("folds a live quote into the last daily, weekly or monthly bar", () => {
    const fri = { t: Date.parse("2026-11-20T00:00:00Z"), o: 10, h: 11, l: 9, c: 10, v: 100 };
    const q = (last: number, ts: string, volume?: number) => ({ last, ts, volume: volume ?? null });
    // Same session: high, close and volume move.
    const moved = mergeQuote([fri], q(12, "2026-11-20T18:00:00Z", 150), "1d");
    expect(moved.at(-1)).toMatchObject({ h: 12, l: 9, c: 12, v: 150 });
    // Next session: a new bar opens.
    const next = mergeQuote([fri], q(9.5, "2026-11-23T15:00:00Z"), "1d");
    expect(next).toHaveLength(2);
    expect(next[1]).toMatchObject({ t: Date.parse("2026-11-23T00:00:00Z"), o: 10, c: 9.5, l: 9.5 });
    // Weekly: Monday's quote starts the next week; Thursday's moves the week of Mon 16th.
    const week = { ...fri, t: Date.parse("2026-11-16T00:00:00Z") };
    expect(mergeQuote([week], q(11, "2026-11-19T15:00:00Z"), "1w")).toHaveLength(1);
    expect(mergeQuote([week], q(11, "2026-11-23T15:00:00Z"), "1w")[1]?.t).toBe(
      Date.parse("2026-11-23T00:00:00Z"),
    );
    // Monthly: stamped with the 1st.
    const month = { ...fri, t: Date.parse("2026-11-02T00:00:00Z") };
    expect(mergeQuote([month], q(11, "2026-11-23T15:00:00Z"), "1M")).toHaveLength(1);
    // An older quote changes nothing.
    expect(mergeQuote([fri], q(50, "2026-11-19T15:00:00Z"), "1d")).toEqual([fri]);
  });
});
