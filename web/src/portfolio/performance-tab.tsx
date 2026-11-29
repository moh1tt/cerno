// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useRef } from "react";
import type { IChartApi } from "lightweight-charts";

import { EmptyState, ErrorState, Skeleton, StatGrid } from "@cerno/ui";

import { usePerformance } from "../lib/api/use-portfolio";

function pct(v: number | null | undefined, d = 2): string {
  if (v == null) return "—";
  return `${(v * 100).toFixed(d)}%`;
}

function PerformanceChart({
  series,
}: {
  series: { date: string; portfolio: number | null; benchmark: number | null }[];
}) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current || series.length < 2) return;

    let chart: IChartApi | null = null;

    void import("lightweight-charts").then(({ createChart, LineSeries }) => {
      if (!containerRef.current) return;
      chart = createChart(containerRef.current, {
        height: 280,
        layout: {
          background: { color: "transparent" },
          textColor: "var(--color-text-secondary, #888)",
        },
        grid: {
          vertLines: { color: "var(--color-border-subtle, #e0e0e0)" },
          horzLines: { color: "var(--color-border-subtle, #e0e0e0)" },
        },
        rightPriceScale: { borderVisible: false },
        timeScale: { borderVisible: false },
      });

      const pfLine = chart.addSeries(LineSeries, {
        color: "var(--color-brand, #2563eb)",
        lineWidth: 2,
        title: "Portfolio",
        priceFormat: { type: "price", precision: 1, minMove: 0.1 },
      });
      const benchLine = chart.addSeries(LineSeries, {
        color: "var(--color-text-secondary, #888)",
        lineWidth: 1,
        lineStyle: 2,
        title: "SPY",
        priceFormat: { type: "price", precision: 1, minMove: 0.1 },
      });

      pfLine.setData(
        series
          .filter((p) => p.portfolio != null)
          .map((p) => ({ time: p.date, value: p.portfolio as number })),
      );
      benchLine.setData(
        series
          .filter((p) => p.benchmark != null)
          .map((p) => ({ time: p.date, value: p.benchmark as number })),
      );

      chart.timeScale().fitContent();
    });

    return () => {
      chart?.remove();
    };
  }, [series]);

  return <div ref={containerRef} className="w-full" />;
}

export function PerformanceTab({ portfolioId }: { portfolioId: number }) {
  const { data, isLoading, error } = usePerformance(portfolioId);

  if (isLoading) return <Skeleton className="h-64 w-full rounded" />;
  if (error) return <ErrorState detail="Could not load performance." />;

  const d = data?.data as
    | {
        series: { date: string; portfolio: number | null; benchmark: number | null }[];
        summary: Record<string, number | null>;
      }
    | undefined;

  if (!d?.series?.length) {
    return (
      <EmptyState
        title="No performance data"
        description="Add buy transactions to see your performance vs SPY."
      />
    );
  }

  const s = d.summary ?? {};

  const stats = [
    { label: "Total return", value: pct(s.total_return) },
    { label: "Ann. return", value: pct(s.annualized_return) },
    { label: "Annual vol", value: pct(s.annual_vol) },
    { label: "Max drawdown", value: pct(s.max_drawdown) },
    {
      label: "Sharpe",
      value:
        s.sharpe != null
          ? (s.sharpe as number).toFixed(2)
          : "—",
    },
    { label: "Bench return (SPY)", value: pct(s.bench_return) },
    { label: "Alpha vs SPY", value: pct(s.alpha) },
    {
      label: "Days",
      value: s.days != null ? String(s.days) : "—",
    },
  ] as const;

  return (
    <div className="flex flex-col gap-6">
      <PerformanceChart series={d.series} />
      <StatGrid items={stats} columns={4} />
    </div>
  );
}
