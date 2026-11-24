// SPDX-License-Identifier: AGPL-3.0-or-later
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { routeTree } from "../routeTree.gen";
import { asTicker } from "./commands";
import { useShell } from "./store";

function health(mode: "demo" | "live") {
  return {
    data: {
      status: "ok",
      version: "1.2.3",
      mode,
      storage: { sqlite: true, duckdb: true },
      configured_providers: [],
    },
    meta: { missing_capabilities: [] },
  };
}

const NVDA = {
  symbol: "NVDA",
  name: "NVIDIA CORP",
  exchange: "Nasdaq",
  type: "common",
  active: true,
  match: "name",
  note: null,
};

function renderApp(path = "/", mode: "demo" | "live" = "demo") {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: Request | string) => {
      const url = typeof input === "string" ? input : input.url;
      const feed = {
        mode: mode === "demo" ? "demo" : null,
        provider: mode === "demo" ? "demo" : null,
        streamed: 0,
        polled: 0,
        poll_provider: null,
        poll_seconds: null,
        error: null,
      };
      const body = url.includes("/health")
        ? health(mode)
        : url.includes("/quotes/status")
          ? { data: feed, meta: {} }
          : url.includes("/securities/search")
            ? { data: /q=nv/i.test(url) ? [NVDA] : [], meta: { provider: "local" } }
            : url.includes("/snapshot")
              ? { data: { symbol: "NVDA", as_of: null, insights: [] }, meta: {} }
              : url.includes("/securities/NVDA")
                ? {
                    data: { ...NVDA, key_stats: { as_of: null, price: null, stats: [] } },
                    meta: { missing_capabilities: [] },
                  }
                : url.includes("/quotes?") || url.includes("/bars/")
                  ? { data: [], meta: {} }
                  : { data: [{ capability: "bars.daily", providers: ["demo"] }], meta: {} };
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
  return router;
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  useShell.setState({
    paletteOpen: false,
    copilotOpen: false,
    shortcutsOpen: false,
    sidebarCollapsed: false,
    theme: "dark",
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("app shell", () => {
  it("renders navigation, top bar, status bar and the demo banner", async () => {
    renderApp();
    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Home" })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Demo mode" })).toHaveTextContent(
      "prices are simulated",
    );
    const status = screen.getByRole("contentinfo", { name: "System status" });
    await waitFor(() => expect(status).toHaveTextContent("v1.2.3"));
    expect(status).toHaveTextContent("Demo replay");
  });

  it("hides the demo banner in live mode and when dismissed", async () => {
    renderApp("/", "live");
    await screen.findByRole("contentinfo", { name: "System status" });
    await waitFor(() => expect(screen.queryByRole("region", { name: "Demo mode" })).toBeNull());
  });

  it("dismisses the demo banner for the session", async () => {
    renderApp();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss demo banner" }));
    expect(screen.queryByRole("region", { name: "Demo mode" })).toBeNull();
    expect(sessionStorage.getItem("cerno.demoBannerDismissed")).toBe("1");
  });

  it("navigates with g-chords", async () => {
    const router = renderApp();
    await screen.findByRole("heading", { name: "Home" });
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "m" });
    await waitFor(() => expect(router.state.location.pathname).toBe("/markets"));
    expect(await screen.findByRole("heading", { name: "Markets" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "g" });
    await waitFor(() => expect(router.state.location.pathname).toBe("/graph"));
  });

  it("ignores shortcuts while typing", async () => {
    const router = renderApp("/settings/appearance");
    await screen.findByRole("heading", { name: "Appearance" });
    const input = screen.getByRole("checkbox");
    fireEvent.keyDown(input, { key: "g" });
    fireEvent.keyDown(input, { key: "m" });
    expect(router.state.location.pathname).toBe("/settings/appearance");
  });

  it("opens the palette with Ctrl+K and jumps to a typed ticker", async () => {
    const router = renderApp();
    await screen.findByRole("heading", { name: "Home" });
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByPlaceholderText("Search tickers, screens, commands…");
    await userEvent.type(input, "nvidia");
    await userEvent.click(await screen.findByText("NVIDIA CORP"));
    await waitFor(() => expect(router.state.location.pathname).toBe("/t/NVDA"));
    expect(await screen.findByRole("heading", { name: /^NVDA/ })).toBeInTheDocument();

    // Reopened: NVDA is a recent, and an unknown ticker can still be opened directly.
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const again = await screen.findByPlaceholderText("Search tickers, screens, commands…");
    expect(await screen.findByText("Recent")).toBeInTheDocument();
    expect(within(screen.getByRole("dialog")).getByText("NVIDIA CORP")).toBeInTheDocument();
    await userEvent.type(again, "zzzz");
    await userEvent.click(await screen.findByText("Open ZZZZ"));
    await waitFor(() => expect(router.state.location.pathname).toBe("/t/ZZZZ"));
  });

  it("runs an Enter typed before results arrive on the best result", async () => {
    const router = renderApp();
    await screen.findByRole("heading", { name: "Home" });
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByPlaceholderText("Search tickers, screens, commands…");
    await userEvent.type(input, "nvidia{Enter}");
    await waitFor(() => expect(router.state.location.pathname).toBe("/t/NVDA"));
  });

  it("opens the shortcut sheet with ? and the Copilot drawer with Ctrl+J", async () => {
    renderApp();
    await screen.findByRole("heading", { name: "Home" });
    fireEvent.keyDown(window, { key: "?" });
    expect(await screen.findByRole("dialog", { name: "Keyboard shortcuts" })).toBeInTheDocument();
    fireEvent.keyDown(document.activeElement ?? window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    fireEvent.keyDown(window, { key: "j", ctrlKey: true });
    const drawer = await screen.findByRole("complementary", { name: "Copilot" });
    expect(drawer).toHaveTextContent("llm.chat");
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("complementary", { name: "Copilot" })).toBeNull(),
    );
  });

  it("toggles the sidebar with Ctrl+\\ and persists it", async () => {
    renderApp();
    await screen.findByRole("heading", { name: "Home" });
    act(() => {
      fireEvent.keyDown(window, { key: "\\", ctrlKey: true });
    });
    expect(useShell.getState().sidebarCollapsed).toBe(true);
    expect(localStorage.getItem("cerno.shell")).toContain('"sidebarCollapsed":true');
  });

  it("applies appearance settings to <html>", async () => {
    renderApp("/settings/appearance");
    await userEvent.click(await screen.findByRole("radio", { name: /Light/ }));
    expect(document.documentElement.dataset.theme).toBe("light");
    await userEvent.click(screen.getByRole("radio", { name: /Compact/ }));
    expect(document.documentElement.dataset.density).toBe("compact");
    await userEvent.click(screen.getByRole("checkbox"));
    expect(document.documentElement.dataset.palette).toBe("cb");
  });

  it("renders a not-found page", async () => {
    renderApp("/nope");
    expect(await screen.findByText("Nothing here")).toBeInTheDocument();
  });
});

describe("asTicker", () => {
  it.each([
    ["nvda", "NVDA"],
    [" BRK.B ", "BRK.B"],
    ["markets", null],
    ["123", null],
    ["", null],
  ])("%s → %s", (q, expected) => {
    expect(asTicker(q)).toBe(expected);
  });
});
