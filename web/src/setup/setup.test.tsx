// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { ProviderInfo } from "../lib/api/use-providers";
import { routeTree } from "../routeTree.gen";
import { PRESETS, formatLimits, presetById, signupLabel, signupsNeeded } from "./presets";
import { failureLabel } from "./provider-row";
import { parseTickers } from "./tickers";

function provider(id: string, over: Partial<ProviderInfo> = {}): ProviderInfo {
  return {
    id,
    display_name: id[0]?.toUpperCase() + id.slice(1),
    homepage: "https://example.com",
    signup_url: `https://example.com/${id}/signup`,
    terms_url: null,
    version: "0.1.0",
    author: "",
    requires_key: true,
    state: "missing_config",
    enabled: true,
    fields: [
      { name: "api_key", env_var: `${id.toUpperCase()}_API_KEY`, secret: true, required: true,
        source: "none" }, // prettier-ignore
    ],
    capabilities: [],
    rate_limits: [{ calls: 60, window: "minute" }],
    budget: [],
    circuit: "closed",
    ...over,
  };
}

describe("presets", () => {
  const installed = [
    provider("finnhub"),
    provider("fmp", { state: "ready" }),
    provider("sec_edgar", { requires_key: false, state: "ready" }),
  ];

  it("counts only keyed providers that still need a key", () => {
    expect(signupsNeeded(presetById("zero"), installed)).toBe(0);
    expect(signupsNeeded(presetById("starter"), installed)).toBe(1); // finnhub; fmp is ready
  });

  it("labels signups and limits in plain words", () => {
    expect(signupLabel(0)).toBe("No signups");
    expect(signupLabel(3)).toBe("3 free signups, ~5 min");
    expect(signupLabel(1)).toBe("1 free signup, ~2 min");
    expect(signupLabel(2, true)).toBe("2 keys to add");
    expect(
      formatLimits([
        { calls: 30, window: "second" },
        { calls: 250, window: "day" },
      ]),
    ).toBe("30 calls/s · 250 calls/day");
  });

  it("defaults to the recommended preset", () => {
    expect(presetById(undefined).id).toBe("starter");
    expect(PRESETS.filter((p) => p.recommended)).toHaveLength(1);
  });

  it("explains rejected keys", () => {
    expect(failureLabel("Finnhub rejected the API key")).toBe(
      "Finnhub rejected the API key — check you copied the whole key",
    );
    expect(failureLabel("No answer from FMP within 20 s")).toBe("No answer from FMP within 20 s");
  });
});

describe("parseTickers", () => {
  it("splits pasted text, normalises and dedupes", () => {
    expect(parseTickers(" aapl, msft\nNVDA;brk.b $tsla aapl")).toEqual({
      tickers: ["AAPL", "MSFT", "NVDA", "BRK.B", "TSLA"],
      rejected: [],
    });
  });

  it("reads the Symbol column of a broker CSV", () => {
    const csv = 'Account,Symbol,Quantity\n1234,AAPL,10\n1234,"VTI",5\n1234,not a ticker!,1\n';
    expect(parseTickers(csv)).toEqual({ tickers: ["AAPL", "VTI"], rejected: ["not a ticker!"] });
  });
});

// --- integration: routes against a fake server -------------------------------------------

interface Server {
  onboarding: Record<string, unknown>;
  providers: ProviderInfo[];
  calls: { method: string; path: string; body: unknown }[];
  mode: "demo" | "live";
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderAt(path: string, server: Server) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const body = request.method === "GET" ? null : await request.json();
      server.calls.push({ method: request.method, path: url.pathname, body });
      const p = url.pathname;
      if (p.endsWith("/health"))
        return json({ data: { status: "ok", version: "1", mode: server.mode,
          storage: { sqlite: true, duckdb: true }, configured_providers: [] }, meta: {} }); // prettier-ignore
      if (p.endsWith("/onboarding")) {
        if (request.method === "PUT") Object.assign(server.onboarding, body);
        return json({ data: server.onboarding, meta: {} });
      }
      if (p.endsWith("/providers")) return json({ data: server.providers, meta: {} });
      const test = /providers\/(\w+)\/test$/.exec(p);
      if (test) {
        const key = (body as { values: Record<string, string> }).values.api_key;
        return json(
          key === "good"
            ? { ok: true, message: "Key accepted", latency_ms: 1234, tested_at: "2026-01-01" }
            : { ok: false, message: "Finnhub rejected the API key", tested_at: "2026-01-01" },
        );
      }
      const save = /providers\/(\w+)\/config$/.exec(p);
      if (save) {
        const updated = { ...server.providers.find((x) => x.id === save[1]), state: "ready" };
        return json(updated);
      }
      return json({ data: [], meta: {} });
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
  return router;
}

function server(over: Partial<Server> = {}): Server {
  return {
    onboarding: {
      status: "new",
      preset: null,
      starter_lists: [],
      tickers: [],
      available_lists: [
        { id: "mega_cap_tech", name: "Mega-cap tech", description: "Big tech.",
          tickers: ["AAPL", "MSFT"] }, // prettier-ignore
      ],
    },
    providers: [
      provider("finnhub"),
      provider("fmp", {
        fields: [{ name: "api_key", env_var: "FMP_API_KEY", secret: true, required: true,
          source: "env" }], // prettier-ignore
        state: "ready",
      }),
    ],
    calls: [],
    mode: "demo",
    ...over,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("first run", () => {
  it("sends a fresh demo install to the welcome screen; Explore demo goes home", async () => {
    const s = server();
    const router = renderAt("/", s);
    await waitFor(() => expect(router.state.location.pathname).toBe("/welcome"));
    await userEvent.click(await screen.findByRole("button", { name: "Explore demo" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    expect(s.onboarding.status).toBe("demo");
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
  });

  it("doesn't redirect live installs or deep links", async () => {
    const live = renderAt("/", server({ mode: "live" }));
    await screen.findByRole("navigation", { name: "Main" });
    await new Promise((r) => setTimeout(r, 20));
    expect(live.state.location.pathname).toBe("/");
  });
});

describe("setup wizard", () => {
  it("tests a key, saves it on success and explains a rejection", async () => {
    const s = server();
    renderAt("/setup?step=keys&preset=starter", s);
    const row = await screen.findByRole("article", { name: "Finnhub" });
    const input = within(row).getByLabelText("API key");
    expect(input).toHaveAttribute("type", "password");

    await userEvent.type(input, "bad");
    await userEvent.click(within(row).getByRole("button", { name: "Test" }));
    expect(await within(row).findByText(/check you copied the whole key/)).toBeInTheDocument();
    expect(s.calls.some((c) => c.method === "PUT")).toBe(false);

    await userEvent.clear(input);
    await userEvent.type(input, "good");
    await userEvent.click(within(row).getByRole("button", { name: "Test" }));
    expect(await within(row).findByText("Connected · 60 calls/min · 1.2 s")).toBeInTheDocument();
    const saved = s.calls.find((c) => c.method === "PUT" && c.path.endsWith("/finnhub/config"));
    expect(saved?.body).toEqual({ values: { api_key: "good" } });
  });

  it("shows env-managed keys read-only and lists unbuilt preset providers", async () => {
    renderAt("/setup?step=keys&preset=max", server());
    const row = await screen.findByRole("article", { name: "Fmp" });
    expect(within(row).getByText("Managed by .env")).toBeInTheDocument();
    expect(within(row).getByLabelText("API key")).toHaveAttribute("readonly");
    expect(
      screen.getByText(/Coming in a later release: .*Marketaux, Reddit, Ollama./),
    ).toBeVisible();
  });

  it("deep-links to a provider row and focuses it", async () => {
    renderAt("/setup?step=keys&preset=zero&provider=finnhub", server());
    const row = await screen.findByRole("article", { name: "Finnhub" });
    await waitFor(() => expect(within(row).getByLabelText("API key")).toHaveFocus());
  });

  it("saves the preset, starter lists and pasted tickers, then finishes", async () => {
    const s = server();
    const router = renderAt("/setup", s);
    await userEvent.click(await screen.findByRole("radio", { name: /Zero keys/ }));
    await userEvent.click(screen.getByRole("button", { name: "Continue with Zero keys" }));
    await waitFor(() => expect(s.onboarding.preset).toBe("zero"));
    await userEvent.click(await screen.findByRole("button", { name: "Next" }));

    await userEvent.click(await screen.findByRole("checkbox", { name: /Mega-cap tech/ }));
    await userEvent.type(screen.getByLabelText("Or paste tickers"), "nvda, tsm");
    await userEvent.tab();
    expect(screen.getByText("2 tickers")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(s.onboarding).toMatchObject({
        starter_lists: ["mega_cap_tech"],
        tickers: ["NVDA", "TSM"],
      }),
    );

    await userEvent.click(await screen.findByRole("button", { name: "Start exploring" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    expect(s.onboarding.status).toBe("done");
  });
});
