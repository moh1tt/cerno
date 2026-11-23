// SPDX-License-Identifier: AGPL-3.0-or-later
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { MINUS } from "../lib/format";
import { CapabilityGate } from "./capability-gate";
import { ConfidencePill, confidenceLevel } from "./confidence-pill";
import { type ColumnDef, DataTable } from "./data-table";
import { DeltaBadge } from "./delta-badge";
import { FreshnessBadge, freshnessLabel } from "./freshness-badge";
import { PercentileBar, percentileBucket } from "./percentile-bar";
import { PriceTicker } from "./price-ticker";
import { ProgressBar } from "./progress-bar";
import { Sparkline, sparklineGeometry } from "./sparkline";
import { StatGrid } from "./stat-grid";
import { ErrorState } from "./states";
import { StatusBar } from "./status-bar";
import { TooltipProvider } from "./tooltip";
import { Wordmark } from "./wordmark";

describe("DeltaBadge", () => {
  it("signs and colours by direction, with optional glyph", () => {
    const { container } = render(
      <>
        <DeltaBadge value={1.237} glyph />
        <DeltaBadge value={-0.874} />
        <DeltaBadge value={0} />
      </>,
    );
    const [up, down, flat] = container.querySelectorAll("[data-direction]");
    expect(up).toHaveTextContent("▲+1.24%");
    expect(up).toHaveClass("text-up");
    expect(down).toHaveTextContent(`${MINUS}0.87%`);
    expect(down).toHaveClass("text-down");
    expect(flat).toHaveClass("text-secondary");
  });
});

describe("PriceTicker", () => {
  it("flashes in the direction of each new price", () => {
    const { container, rerender } = render(<PriceTicker price={100} changePercent={1} />);
    const price = () => container.querySelector("[class*='tnum']") as HTMLElement;
    expect(price().dataset.flash).toBeUndefined();
    rerender(<PriceTicker price={101} changePercent={1} />);
    expect(price().dataset.flash).toBe("up");
    rerender(<PriceTicker price={99.5} changePercent={1} />);
    expect(price().dataset.flash).toBe("down");
    expect(price()).toHaveClass("animate-flash-down");
  });

  it("can disable the flash and shows non-real-time freshness", () => {
    const { container, rerender } = render(
      <PriceTicker price={10} flash={false} freshness={{ kind: "delayed", minutes: 15 }} />,
    );
    rerender(<PriceTicker price={11} flash={false} freshness={{ kind: "delayed", minutes: 15 }} />);
    expect(container.querySelector("[data-flash]")).toBeNull();
    expect(screen.getByText("Delayed 15m")).toBeInTheDocument();
  });
});

describe("FreshnessBadge", () => {
  it("labels every kind", () => {
    const at = new Date("2026-01-05T21:00:00Z"); // 16:00 New York
    expect(freshnessLabel({ kind: "realtime" })).toBe("Real-time");
    expect(freshnessLabel({ kind: "delayed", minutes: 15 })).toBe("Delayed 15m");
    expect(freshnessLabel({ kind: "eod" })).toBe("EOD");
    expect(freshnessLabel({ kind: "asof", at })).toBe("As of Jan 5, 16:00 ET");
    expect(freshnessLabel({ kind: "demo" })).toBe("Demo");
  });

  it("reveals the provider on click", async () => {
    render(
      <FreshnessBadge
        freshness={{ kind: "realtime" }}
        provider={{ id: "finnhub", name: "Finnhub" }}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /real-time, source/i }));
    expect(await screen.findByText("Finnhub")).toBeInTheDocument();
  });
});

describe("Sparkline", () => {
  it("scales points into the box and places the baseline", () => {
    const g = sparklineGeometry([10, 20, 15], 60, 20, 10);
    expect(g.points).toEqual([
      [1, 19],
      [30, 1],
      [59, 10],
    ]);
    expect(g.baselineY).toBe(19);
    expect(sparklineGeometry([5, 5], 60, 20).points[0]?.[1]).toBe(19); // flat series
  });

  it("describes the trend for assistive tech", () => {
    render(<Sparkline values={[10, 12, 11]} baseline={12.5} />);
    expect(screen.getByRole("img")).toHaveAttribute("aria-label", "Trend down, 10.00 to 11.00");
  });
});

describe("StatGrid", () => {
  it("renders terms, values and focusable definitions", async () => {
    render(
      <TooltipProvider>
        <StatGrid
          items={[
            { label: "P/E", value: "31.2", definition: "Price over earnings." },
            { label: "Beta", value: "1.1" },
          ]}
        />
      </TooltipProvider>,
    );
    expect(screen.getByText("31.2")).toBeInTheDocument();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "P/E" })).toHaveFocus();
    expect((await screen.findAllByText("Price over earnings.")).length).toBeGreaterThan(0);
  });
});

describe("ProgressBar", () => {
  it("clamps and exposes progress, or indeterminate when the size is unknown", () => {
    render(
      <>
        <ProgressBar label="Prices" value={0.4} valueText="200 of 500 symbols" />
        <ProgressBar label="Over" value={1.7} />
        <ProgressBar label="Universe" value={null} />
      </>,
    );
    const prices = screen.getByRole("progressbar", { name: "Prices" });
    expect(prices).toHaveAttribute("aria-valuenow", "40");
    expect(prices).toHaveAttribute("aria-valuetext", "200 of 500 symbols");
    expect(screen.getByRole("progressbar", { name: "Over" })).toHaveAttribute(
      "aria-valuenow",
      "100",
    );
    const universe = screen.getByRole("progressbar", { name: "Universe" });
    expect(universe).not.toHaveAttribute("aria-valuenow");
    expect(universe.querySelector("[data-indeterminate]")).not.toBeNull();
  });
});

describe("PercentileBar", () => {
  it("buckets into quintiles and exposes a meter", () => {
    expect([0, 19.9, 20, 59, 80, 100, 140].map(percentileBucket)).toEqual([0, 0, 1, 2, 4, 4, 4]);
    render(<PercentileBar label="Quality" value={73.4} median={50} />);
    const meter = screen.getByRole("meter", { name: "Quality" });
    expect(meter).toHaveAttribute("aria-valuenow", "73");
    expect(meter.querySelector("[data-bucket='3']")).not.toBeNull();
  });

  it("handles missing data", () => {
    render(<PercentileBar value={null} />);
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuetext", "No data");
    expect(screen.getByText("—")).toBeInTheDocument();
  });
});

describe("ConfidencePill", () => {
  it("buckets confidence", () => {
    expect([0.95, 0.8, 0.79, 0.5, 0.49].map(confidenceLevel)).toEqual([
      "high",
      "high",
      "med",
      "med",
      "low",
    ]);
    render(<ConfidencePill confidence={0.923} />);
    expect(screen.getByText(/High · 92%/)).toBeInTheDocument();
  });
});

describe("CapabilityGate", () => {
  it("renders children when the capability is present", () => {
    render(
      <CapabilityGate missing={false} capability="news.headlines" reason="x">
        <p>headlines</p>
      </CapabilityGate>,
    );
    expect(screen.getByText("headlines")).toBeInTheDocument();
  });

  it("names the capability and deep-links the best provider", async () => {
    const onAddKey = vi.fn();
    render(
      <CapabilityGate
        missing
        capability="news.headlines"
        reason="Headlines need a news provider."
        unlockedBy={[{ id: "finnhub", name: "Finnhub", note: "free key" }]}
        onAddKey={onAddKey}
      >
        <p>headlines</p>
      </CapabilityGate>,
    );
    expect(screen.queryByText("headlines")).toBeNull();
    const gate = screen.getByRole("region", { name: "Data source needed" });
    expect(within(gate).getByText("news.headlines")).toBeInTheDocument();
    expect(within(gate).getByText("Finnhub")).toBeInTheDocument();
    await userEvent.click(within(gate).getByRole("button", { name: "Add key" }));
    expect(onAddKey).toHaveBeenCalledWith("finnhub");
  });
});

describe("StatusBar", () => {
  it("summarises market, stream, jobs, warnings and version", async () => {
    const onClick = vi.fn();
    render(
      <StatusBar
        market={{ state: "open" }}
        stream={{ state: "live", provider: "Finnhub", symbols: 18 }}
        jobs={{ running: 1, queued: 2, onClick }}
        warnings={["FMP budget 92% used"]}
        version="0.1.0"
      />,
    );
    const bar = screen.getByRole("contentinfo", { name: "System status" });
    expect(bar).toHaveTextContent("Market open");
    expect(bar).toHaveTextContent("Live · Finnhub · 18 symbols");
    expect(bar).toHaveTextContent("FMP budget 92% used");
    expect(bar).toHaveTextContent("v0.1.0");
    await userEvent.click(screen.getByRole("button", { name: /1 running · 2 queued/ }));
    expect(onClick).toHaveBeenCalled();
  });

  it("hides the jobs indicator when idle", () => {
    render(<StatusBar jobs={{ running: 0 }} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("states", () => {
  it("error state is an alert with retry", async () => {
    const onRetry = vi.fn();
    render(<ErrorState detail="Timed out." onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Timed out.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("wordmark has an accessible name", () => {
    render(<Wordmark />);
    expect(screen.getByRole("img", { name: "Cerno" })).toBeInTheDocument();
  });
});

interface R {
  symbol: string;
  price: number;
}

describe("DataTable", () => {
  const columns: ColumnDef<R, unknown>[] = [
    { accessorKey: "symbol", header: "Symbol" },
    { accessorKey: "price", header: "Price", meta: { numeric: true } },
  ];
  beforeEach(() => {
    // jsdom has no layout; give the scroll viewport a real size so rows virtualize in.
    vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(600);
    vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(800);
  });
  afterEach(() => vi.restoreAllMocks());

  const data: R[] = [
    { symbol: "MSFT", price: 400 },
    { symbol: "AAPL", price: 200 },
    { symbol: "NVDA", price: 900 },
  ];

  function setup(onRowOpen = vi.fn()) {
    render(
      <DataTable
        label="Watchlist"
        columns={columns}
        data={data}
        getRowId={(r) => r.symbol}
        onRowOpen={onRowOpen}
      />,
    );
    const grid = screen.getByRole("grid", { name: "Watchlist" });
    const symbols = () =>
      within(grid)
        .getAllByRole("row")
        .slice(1)
        .map((r) => r.firstChild?.textContent);
    return { grid, symbols, onRowOpen };
  }

  it("sorts by clicking a header", async () => {
    const { symbols } = setup();
    expect(symbols()).toEqual(["MSFT", "AAPL", "NVDA"]);
    const price = screen.getByRole("button", { name: "Price" });
    await userEvent.click(price); // numbers sort largest first
    expect(symbols()).toEqual(["NVDA", "MSFT", "AAPL"]);
    expect(screen.getByRole("columnheader", { name: /Price/ })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
    await userEvent.click(price);
    expect(symbols()).toEqual(["AAPL", "MSFT", "NVDA"]);
    expect(screen.getAllByRole("gridcell")[1]).toHaveClass("tnum", "text-right");
  });

  it("moves with the keyboard and opens with Enter", () => {
    const { grid, onRowOpen } = setup();
    act(() => grid.focus());
    fireEvent.keyDown(grid, { key: "ArrowDown" });
    fireEvent.keyDown(grid, { key: "ArrowDown" });
    expect(grid).toHaveAttribute("aria-activedescendant", "row-NVDA");
    fireEvent.keyDown(grid, { key: "ArrowDown" }); // clamps at the end
    fireEvent.keyDown(grid, { key: "Enter" });
    expect(onRowOpen).toHaveBeenCalledWith({ symbol: "NVDA", price: 900 });
    fireEvent.keyDown(grid, { key: "Home" });
    expect(grid).toHaveAttribute("aria-activedescendant", "row-MSFT");
  });

  it("opens on double click", async () => {
    const { onRowOpen } = setup();
    await userEvent.dblClick(screen.getByText("AAPL"));
    expect(onRowOpen).toHaveBeenCalledWith({ symbol: "AAPL", price: 200 });
  });
});
