// SPDX-License-Identifier: AGPL-3.0-or-later
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  LineStyle,
  TickMarkType,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
  createChart,
  createSeriesMarkers,
} from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  DeltaBadge,
  ErrorState,
  Skeleton,
  Tooltip,
  cn,
  cssVar,
  formatCompact,
  formatNumber,
  toRgba,
  useThemeVersion,
} from "@cerno/ui";

import { useProviders } from "../lib/api/use-providers";
import { type BarEvent, isIntraday, useBars } from "../lib/live/bars";
import { NEW_YORK, RANGES, type RangeId, barAt, lastSessions } from "./format";

const DEFAULT_RANGE = RANGES[5] ?? { id: "1Y", tf: "1d", from: () => undefined };

const time = (ms: number) => (ms / 1000) as UTCTimestamp;

export function formatter(intraday: boolean) {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: intraday ? NEW_YORK : "UTC",
    ...(intraday
      ? { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }
      : { year: "numeric", month: "short", day: "numeric" }),
  });
  return (t: Time) => fmt.format((t as number) * 1000);
}

/** Axis labels sized to the tick: the year at year boundaries, the month at month
 * boundaries, then day or time. Full dates collide at the left edge. */
export function tickFormatter(intraday: boolean) {
  const zone = intraday ? NEW_YORK : "UTC";
  const year = new Intl.DateTimeFormat("en-US", { timeZone: zone, year: "numeric" });
  const month = new Intl.DateTimeFormat("en-US", { timeZone: zone, month: "short" });
  const day = new Intl.DateTimeFormat("en-US", { timeZone: zone, month: "short", day: "numeric" });
  const clock = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    hour: "numeric",
    minute: "2-digit",
  });
  return (t: Time, type: TickMarkType) => {
    const d = (t as number) * 1000;
    switch (type) {
      case TickMarkType.Year:
        return year.format(d);
      case TickMarkType.Month:
        return month.format(d);
      case TickMarkType.DayOfMonth:
        return day.format(d);
      default:
        return clock.format(d);
    }
  };
}

export function canDraw(): boolean {
  try {
    return document.createElement("canvas").getContext("2d") != null;
  } catch {
    return false;
  }
}

interface Hover {
  t: number;
  c: number;
  v: number;
}

/** EQ-1 compact price chart: area series, ranges, split/dividend markers, crosshair readout. */
export function PriceChart({ symbol, className }: { symbol: string; className?: string }) {
  const [rangeId, setRangeId] = useState<RangeId>("1Y");
  const range = RANGES.find((r) => r.id === rangeId) ?? DEFAULT_RANGE;
  const from = useMemo(() => range.from(new Date()), [range]);
  const query = useBars(symbol, range.tf, "split", from);
  const intraday = isIntraday(range.tf);
  const bars = useMemo(() => {
    const all = query.data?.bars ?? [];
    return range.sessions ? lastSessions(all, range.sessions) : all;
  }, [query.data, range.sessions]);
  const events = useMemo<BarEvent[]>(() => query.data?.events ?? [], [query.data]);

  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<"Area"> | null>(null);
  const markers = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const [failed] = useState(() => !canDraw());
  const [hover, setHover] = useState<Hover | null>(null);
  const theme = useThemeVersion();
  const providers = useProviders();

  // Create once; the canvas follows the container's size.
  useEffect(() => {
    const el = box.current;
    if (!el || failed) return;
    try {
      const c = createChart(el, {
        autoSize: true,
        layout: {
          background: { type: ColorType.Solid, color: "transparent" },
          fontFamily: getComputedStyle(el).fontFamily,
          fontSize: 11,
        },
        grid: { vertLines: { visible: false } },
        rightPriceScale: { borderVisible: false },
        timeScale: { borderVisible: false, fixLeftEdge: true, fixRightEdge: true },
        crosshair: { mode: CrosshairMode.Magnet },
        handleScroll: false,
        handleScale: false,
      });
      const s = c.addSeries(AreaSeries, { lineWidth: 2, priceLineVisible: false });
      chart.current = c;
      series.current = s;
      markers.current = createSeriesMarkers(s, []);
      c.subscribeCrosshairMove((p) => {
        const point = p.time != null ? p.seriesData.get(s) : undefined;
        if (!point || !("value" in point)) return setHover(null);
        setHover({ t: (p.time as number) * 1000, c: Number(point.value), v: 0 });
      });
      return () => {
        c.remove();
        chart.current = series.current = markers.current = null;
      };
    } catch {
      return undefined; // the overlay below explains
    }
  }, [failed]);

  const first = bars[0];
  const last = bars.at(-1);
  const up = !first || !last || last.c >= first.o;

  // Colours follow the theme and the range's direction.
  useEffect(() => {
    const el = box.current;
    if (!el || !chart.current || !series.current) return;
    const line = cssVar(el, up ? "--up" : "--down");
    const text = toRgba(cssVar(el, "--text-tertiary"));
    const grid = toRgba(cssVar(el, "--border-subtle"), 0.6);
    chart.current.applyOptions({
      layout: { textColor: text },
      grid: { horzLines: { color: grid, style: LineStyle.Dotted } },
      crosshair: {
        vertLine: { color: text, labelBackgroundColor: toRgba(cssVar(el, "--bg-elevated")) },
        horzLine: { color: text, labelBackgroundColor: toRgba(cssVar(el, "--bg-elevated")) },
      },
      localization: { timeFormatter: formatter(intraday) },
      timeScale: {
        timeVisible: intraday,
        tickMarkFormatter: tickFormatter(intraday),
      },
    });
    series.current.applyOptions({
      lineColor: toRgba(line),
      topColor: toRgba(line, 0.22),
      bottomColor: toRgba(line, 0),
    });
  }, [theme, up, intraday]);

  // Data and markers.
  useEffect(() => {
    if (!series.current || !chart.current) return;
    series.current.setData(bars.map((b) => ({ time: time(b.t), value: b.c })));
    const el = box.current;
    const color = el ? toRgba(cssVar(el, "--text-secondary")) : "#888";
    const list: SeriesMarker<Time>[] = [];
    for (const e of intraday ? [] : events) {
      const bar = bars[barAt(bars, Date.parse(`${e.t}T00:00:00Z`))];
      if (!bar) continue;
      list.push({
        time: time(bar.t),
        position: "belowBar",
        shape: "circle",
        color,
        text: e.kind === "split" ? "S" : "D",
        size: 0.6,
      });
    }
    markers.current?.setMarkers(list);
    chart.current.timeScale().fitContent();
  }, [bars, events, intraday]);

  const shown = hover ?? (last ? { t: last.t, c: last.c, v: last.v } : null);
  const change = first && shown ? shown.c / first.o - 1 : null;
  const splits = events.filter((e) => e.kind === "split").length;
  const dividends = events.length - splits;
  const providerId = query.data?.meta.provider;
  const source = providerId
    ? (providers.data?.find((p) => p.id === providerId)?.display_name ?? providerId)
    : null;

  return (
    <section
      aria-label={`${symbol} price chart`}
      className={cn(
        "flex flex-col gap-2 rounded-card border border-subtle bg-surface p-4",
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="tnum flex items-baseline gap-2 text-dense" aria-live="off">
          {shown ? (
            <>
              <span className="text-tertiary">
                {formatter(intraday)(time(shown.t))}
                {intraday ? " ET" : ""}
              </span>
              <span className="font-medium text-primary">{formatNumber(shown.c, 2)}</span>
              {change != null && <DeltaBadge value={change * 100} digits={2} />}
            </>
          ) : (
            <span className="text-tertiary">&nbsp;</span>
          )}
        </div>
        <div role="tablist" aria-label="Chart range" className="ml-auto flex gap-0.5">
          {RANGES.map((r) => (
            <button
              key={r.id}
              type="button"
              role="tab"
              aria-selected={r.id === rangeId}
              onClick={() => setRangeId(r.id)}
              className={cn(
                "h-7 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary",
                r.id === rangeId && "bg-hover font-medium text-primary",
              )}
            >
              {r.id}
            </button>
          ))}
        </div>
      </div>
      <div className="relative h-72">
        <div ref={box} className="absolute inset-0" />
        {failed ? (
          <ErrorState title="Chart unavailable" detail="This browser can't draw the chart." />
        ) : query.isError ? (
          <div className="absolute inset-0 grid place-items-center bg-surface">
            <ErrorState
              title="Prices didn't load"
              detail="The price request failed."
              onRetry={() => void query.refetch()}
            />
          </div>
        ) : query.isPending ? (
          <Skeleton className="absolute inset-0 rounded-card" />
        ) : bars.length === 0 ? (
          <p className="absolute inset-0 grid place-items-center text-body text-tertiary">
            No prices for this range yet.
          </p>
        ) : null}
      </div>
      {(splits > 0 || dividends > 0) && (
        <p className="text-micro text-tertiary">
          Markers:{" "}
          <Tooltip content="Split: prices before it are adjusted for the share change.">
            <span tabIndex={0}>S split</span>
          </Tooltip>
          {" · "}
          <Tooltip content="Dividend ex-date (cash per share in the Financials tab).">
            <span tabIndex={0}>D dividend</span>
          </Tooltip>
          {source ? ` · prices from ${source}` : ""}
        </p>
      )}
      <span className="sr-only">
        {last ? `Last ${formatNumber(last.c, 2)}, volume ${formatCompact(last.v)}` : ""}
      </span>
    </section>
  );
}
