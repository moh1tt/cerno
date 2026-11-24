// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Chart tab (EQ-10..14): candles, bars, line, area or Heikin-Ashi; up to six indicators
 * computed server-side (CLAUDE.md rule 7) in the price pane or their own panes, one
 * crosshair across panes; compare up to five symbols in % from the first visible bar;
 * the last bar follows live quotes; ←/→ scroll, +/- zoom, 1-7 intervals.
 */
import { useQueries } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import {
  AreaSeries,
  BarSeries,
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  LineSeries,
  LineStyle,
  PriceScaleMode,
  type SeriesMarker,
  type SeriesType,
  type Time,
  type UTCTimestamp,
  type WhitespaceData,
  createChart,
  createSeriesMarkers,
} from "lightweight-charts";
import { Plus, Settings2, Table2, X } from "lucide-react";
import { DropdownMenu, Popover } from "radix-ui";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";

import {
  CapabilityGate,
  type ColumnDef,
  DataTable,
  DeltaBadge,
  ErrorState,
  type Freshness,
  FreshnessBadge,
  type GateProvider,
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
import { type MetricDef, useMetrics } from "../lib/api/use-security";
import {
  type ChartBar,
  type DailyTf,
  type Indicator,
  barsQueryOptions,
  isIntraday,
  mergeQuote,
  useBars,
} from "../lib/live/bars";
import { useQuote } from "../lib/live/quotes";
import { marketState } from "../shell/market-hours";
import {
  CHART_TYPES,
  type ChartType,
  type ChartView,
  INDICATORS,
  INTERVALS,
  MAX_COMPARE,
  MAX_INDICATORS,
  canonical,
  cleanSymbols,
  indicatorDef,
  indicatorLabel,
  useChartPrefs,
} from "./chart-settings";
import { barAt } from "./format";
import { canDraw, formatter, tickFormatter } from "./price-chart";
import { VolumeProfile } from "./volume-profile";

const INTRADAY: readonly GateProvider[] = [
  { id: "alpaca", name: "Alpaca", note: "free key, IEX" },
  { id: "tiingo", name: "Tiingo", note: "free key" },
  { id: "polygon", name: "Polygon", note: "free key, delayed" },
];
const DAILY: readonly GateProvider[] = [
  { id: "tiingo", name: "Tiingo", note: "free key" },
  { id: "alpaca", name: "Alpaca", note: "free key" },
];

const SUB_PANE_HEIGHT = 112;
const TIME_AXIS = 28;

/** Chart height in px: the price pane keeps about 390 px however many sub-panes. */
function chartHeight(subPanes: number): number {
  return 420 + subPanes * (SUB_PANE_HEIGHT - 30);
}
const INDICATOR_TOKENS = ["--cat-1", "--cat-3", "--cat-6", "--cat-5", "--cat-7", "--cat-2"];
const COMPARE_TOKENS = ["--cat-4", "--cat-2", "--cat-7", "--cat-6", "--cat-8"];
const EMPTY: ChartBar[] = [];

const time = (ms: number) => (ms / 1000) as UTCTimestamp;

function monthsBack(today: Date, months: number): string {
  const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()));
  d.setUTCMonth(d.getUTCMonth() - months);
  return d.toISOString().slice(0, 10);
}

interface Handles {
  chart: IChartApi;
  main: ISeriesApi<SeriesType>;
  volume: ISeriesApi<"Histogram"> | null;
  markers: ISeriesMarkersPluginApi<Time>;
  /** Indicator spec → its series, in the server's line order. */
  lines: Map<string, ISeriesApi<"Line" | "Histogram">[]>;
  compares: Map<string, ISeriesApi<"Line">>;
  profile: VolumeProfile | null;
  /** Pane index of each sub-pane indicator. */
  panes: Map<string, number>;
}

/** Line order per kind, as the server names them. */
const LINE_KEYS: Record<string, readonly string[]> = {
  bb: ["upper", "middle", "lower"],
  macd: ["histogram", "macd", "signal"],
};

function lineKeys(spec: string): readonly string[] {
  return LINE_KEYS[spec.split(":")[0] ?? ""] ?? ["value"];
}

function freshness(
  meta: { provider?: string | null; fetched_at?: string | null } | undefined,
  live: boolean,
): Freshness {
  if (meta?.provider === "demo") return { kind: "demo" };
  if (live) return { kind: "realtime" };
  return meta?.fetched_at ? { kind: "asof", at: new Date(meta.fetched_at) } : { kind: "eod" };
}

/** Keys don't steer the chart while the user types or a menu is open. */
function ignoreKey(e: KeyboardEvent): boolean {
  if (e.metaKey || e.ctrlKey || e.altKey) return true;
  const t = e.target;
  if (!(t instanceof HTMLElement)) return false;
  return (
    t.isContentEditable ||
    /INPUT|TEXTAREA|SELECT/.test(t.tagName) ||
    t.closest("[role=menu],[role=dialog]") != null
  );
}

export function ChartTab({
  symbol,
  view,
  onView,
}: {
  symbol: string;
  view: ChartView;
  onView: (patch: Partial<ChartView>) => void;
}) {
  const navigate = useNavigate();
  const interval = useMemo(
    () =>
      INTERVALS.find((i) => i.tf === view.tf) ?? INTERVALS[4] ?? { tf: "1d" as const, label: "1D" },
    [view.tf],
  );
  const intraday = isIntraday(interval.tf);
  const heikin = view.type === "heikin";
  const comparing = view.cmp.length > 0;
  const from = useMemo(
    () => (interval.months ? monthsBack(new Date(), interval.months) : undefined),
    [interval],
  );
  const specs = useMemo(() => [...view.ind, ...(heikin ? ["ha"] : [])], [view.ind, heikin]);
  const query = useBars(symbol, interval.tf, "split", from, specs);
  const compareQueries = useQueries({
    queries: view.cmp.map((s) => barsQueryOptions(s, interval.tf, "split", from)),
  });
  const { quote } = useQuote(symbol);
  const metrics = useMetrics();
  const providers = useProviders();
  const theme = useThemeVersion();
  const [failed] = useState(() => !canDraw());
  const showVolume = useChartPrefs((s) => s.volume);
  const setPrefs = useChartPrefs((s) => s.set);
  const [table, setTable] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [paneTops, setPaneTops] = useState<number[]>([]);
  const [firstVisible, setFirstVisible] = useState(0);

  const raw = query.data?.bars ?? EMPTY;
  const indicators = useMemo(() => query.data?.indicators ?? [], [query.data]);
  // The newest daily bar follows quotes during the regular session (intraday bars follow
  // the minute stream in useBars). Heikin-Ashi candles wait for the next refetch.
  const bars = useMemo(() => {
    if (intraday || heikin || !quote || marketState(new Date(quote.ts)) !== "open") return raw;
    return mergeQuote(raw, quote, interval.tf as DailyTf);
  }, [raw, quote, intraday, heikin, interval.tf]);
  const byId = useMemo(() => new Map(indicators.map((i) => [i.id, i])), [indicators]);
  const overlays = view.ind.filter((s) => indicatorDef(s)?.placement === "price");
  const subPanes = view.ind.filter((s) => indicatorDef(s)?.placement === "pane");
  const shownOverlays = comparing ? [] : overlays;

  const box = useRef<HTMLDivElement>(null);
  const handles = useRef<Handles | null>(null);
  const savedRange = useRef<{ from: number; to: number } | null>(null);
  const framed = useRef<string | null>(null);
  const shown = useRef<{ bars: ChartBar[]; rest: unknown[] }>({ bars: [], rest: [] });

  const structure = JSON.stringify([view.type, shownOverlays, subPanes, view.cmp, showVolume]);

  // (Re)build the chart when its series change; the visible range carries over.
  useEffect(() => {
    const el = box.current;
    if (!el || failed) return;
    let c: IChartApi;
    try {
      c = createChart(el, {
        autoSize: true,
        layout: {
          background: { type: ColorType.Solid, color: "transparent" },
          fontFamily: getComputedStyle(el).fontFamily,
          fontSize: 11,
        },
        grid: { vertLines: { visible: false } },
        rightPriceScale: { borderVisible: false },
        timeScale: { borderVisible: false, rightOffset: 4 },
        crosshair: { mode: CrosshairMode.Normal },
      });
    } catch {
      return undefined;
    }
    const type = view.type;
    const main: ISeriesApi<SeriesType> =
      type === "line"
        ? c.addSeries(LineSeries, { lineWidth: 2 })
        : type === "area"
          ? c.addSeries(AreaSeries, { lineWidth: 2 })
          : type === "bars"
            ? c.addSeries(BarSeries, { thinBars: false })
            : c.addSeries(CandlestickSeries, {});
    const volume = showVolume
      ? c.addSeries(HistogramSeries, {
          priceScaleId: "vol",
          priceFormat: { type: "volume" },
          lastValueVisible: false,
          priceLineVisible: false,
        })
      : null;
    volume?.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    const h: Handles = {
      chart: c,
      main,
      volume,
      markers: createSeriesMarkers(main, []),
      lines: new Map(),
      compares: new Map(),
      profile: null,
      panes: new Map(),
    };
    const quiet = {
      lastValueVisible: false,
      priceLineVisible: false,
      crosshairMarkerVisible: false,
    };
    for (const spec of JSON.parse(structure)[1] as string[]) {
      if (spec.startsWith("vp")) {
        h.profile = new VolumeProfile();
        main.attachPrimitive(h.profile);
        continue;
      }
      h.lines.set(
        spec,
        lineKeys(spec).map((key) =>
          c.addSeries(LineSeries, {
            ...quiet,
            lineWidth: 1,
            lineStyle: key === "middle" ? LineStyle.Dashed : LineStyle.Solid,
          }),
        ),
      );
    }
    let pane = 1;
    for (const spec of JSON.parse(structure)[2] as string[]) {
      const series = lineKeys(spec).map((key) =>
        key === "histogram"
          ? c.addSeries(HistogramSeries, { ...quiet, priceLineVisible: false }, pane)
          : c.addSeries(
              LineSeries,
              {
                lineWidth: 1,
                priceLineVisible: false,
                ...(spec.startsWith("obv") ? { priceFormat: { type: "volume" as const } } : {}),
              },
              pane,
            ),
      );
      if (spec.startsWith("rsi")) {
        for (const level of [70, 30])
          series[0]?.createPriceLine({
            price: level,
            lineStyle: LineStyle.Dotted,
            lineWidth: 1,
            axisLabelVisible: false,
            color: "rgba(128,128,128,0.6)",
          });
      }
      h.lines.set(spec, series);
      h.panes.set(spec, pane);
      pane += 1;
    }
    for (const sym of view.cmp)
      h.compares.set(sym, c.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: false }));
    // Stretch factors keep the split when the chart resizes.
    const panes = c.panes();
    panes[0]?.setStretchFactor(
      chartHeight(panes.length - 1) - TIME_AXIS - (panes.length - 1) * SUB_PANE_HEIGHT,
    );
    for (const p of panes.slice(1)) p.setStretchFactor(SUB_PANE_HEIGHT);
    // Compare: percentage on the price pane only; sub-panes keep their own units.
    panes.forEach((p, k) =>
      p.priceScale("right").applyOptions({
        mode: k === 0 && view.cmp.length ? PriceScaleMode.Percentage : PriceScaleMode.Normal,
      }),
    );

    c.subscribeCrosshairMove((p) =>
      setHover(p.logical != null && p.time != null ? Math.round(p.logical) : null),
    );
    c.timeScale().subscribeVisibleLogicalRangeChange((r) =>
      setFirstVisible(r ? Math.max(0, Math.ceil(r.from)) : 0),
    );
    const measure = () => {
      let top = 0;
      setPaneTops(
        c.panes().map((p) => {
          const at = top;
          top += p.getHeight() + 1; // separator
          return at;
        }),
      );
    };
    const resize = new ResizeObserver(() => requestAnimationFrame(measure));
    resize.observe(el);
    handles.current = h;
    shown.current = { bars: [], rest: [] };
    return () => {
      resize.disconnect();
      const range = c.timeScale().getVisibleLogicalRange();
      savedRange.current = range ? { from: range.from, to: range.to } : null;
      c.remove();
      handles.current = null;
    };
    // `structure` captures the series layout; view.* inside are part of it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structure, failed]);

  // Colours follow the theme.
  useEffect(() => {
    const h = handles.current;
    const el = box.current;
    if (!h || !el) return;
    const up = toRgba(cssVar(el, "--up"));
    const down = toRgba(cssVar(el, "--down"));
    const text = toRgba(cssVar(el, "--text-tertiary"));
    const grid = toRgba(cssVar(el, "--border-subtle"), 0.6);
    const label = toRgba(cssVar(el, "--bg-elevated"));
    const accent = toRgba(cssVar(el, "--text-primary"));
    h.chart.applyOptions({
      layout: {
        textColor: text,
        panes: { separatorColor: toRgba(cssVar(el, "--border-subtle")), separatorHoverColor: grid },
      },
      grid: { horzLines: { color: grid, style: LineStyle.Dotted } },
      crosshair: {
        vertLine: { color: text, labelBackgroundColor: label },
        horzLine: { color: text, labelBackgroundColor: label },
      },
      localization: { timeFormatter: formatter(intraday) },
      timeScale: { timeVisible: intraday, tickMarkFormatter: tickFormatter(intraday) },
    });
    // Design system §6: up candles hollow, down filled.
    h.main.applyOptions({
      upColor: "rgba(0,0,0,0)",
      downColor: down,
      borderUpColor: up,
      borderDownColor: down,
      wickUpColor: up,
      wickDownColor: down,
      color: accent,
      lineColor: accent,
      topColor: toRgba(cssVar(el, "--text-primary"), 0.16),
      bottomColor: toRgba(cssVar(el, "--text-primary"), 0),
    });
    [...h.lines.entries()].forEach(([spec, series], i) => {
      const color = toRgba(cssVar(el, INDICATOR_TOKENS[i % INDICATOR_TOKENS.length] ?? "--cat-1"));
      series.forEach((s, j) => {
        if (spec.startsWith("macd") && j === 0) return; // histogram: per-bar colours
        const second = spec.startsWith("macd") && j === 2;
        s.applyOptions({ color: second ? toRgba(cssVar(el, "--cat-3")) : color });
      });
    });
    view.cmp.forEach((sym, i) =>
      h.compares.get(sym)?.applyOptions({
        color: toRgba(cssVar(el, COMPARE_TOKENS[i % COMPARE_TOKENS.length] ?? "--cat-4")),
      }),
    );
    // Runs after the build effect above in the same commit (`structure`).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structure, theme, intraday]);

  const compareData = compareQueries.map((q) => q.data);
  const compareKey = compareData.map((d) => d?.bars.length ?? -1).join(",");

  // Data: whole series on change, only the last bar when a live tick moved it.
  useEffect(() => {
    const h = handles.current;
    const el = box.current;
    if (!h || !el) return;
    const up = toRgba(cssVar(el, "--up"), 0.35);
    const down = toRgba(cssVar(el, "--down"), 0.35);
    const volumeBar = (b: ChartBar) => ({
      time: time(b.t),
      value: b.v,
      color: b.c >= b.o ? up : down,
    });
    const priceBar = (b: ChartBar) =>
      view.type === "line" || view.type === "area"
        ? { time: time(b.t), value: b.c }
        : { time: time(b.t), open: b.o, high: b.h, low: b.l, close: b.c };

    // A tick only replaces or appends the last bar; anything else redraws everything.
    // `raw[0]` changes on a refetch; a live minute only replaces the last element.
    const rest = [structure, raw[0], byId, compareKey, theme, heikin, view.type, view.win];
    const { bars: prev, rest: prevRest } = shown.current;
    const tickOnly =
      prev.length > 1 &&
      !heikin &&
      rest.every((x, k) => x === prevRest[k]) &&
      bars.length >= prev.length &&
      bars.length - prev.length <= 1 &&
      bars[prev.length - 2] === prev[prev.length - 2];
    shown.current = { bars, rest };
    if (tickOnly) {
      const last = bars.at(-1);
      if (last) {
        h.main.update(priceBar(last));
        h.volume?.update(volumeBar(last));
      }
      return;
    }

    if (heikin) {
      const ha = byId.get("ha")?.lines;
      h.main.setData(
        raw.map((b, i) => {
          const o = ha?.open?.[i];
          const hi = ha?.high?.[i];
          const lo = ha?.low?.[i];
          const c = ha?.close?.[i];
          return o != null && hi != null && lo != null && c != null
            ? { time: time(b.t), open: o, high: hi, low: lo, close: c }
            : ({ time: time(b.t) } as WhitespaceData<Time>);
        }),
      );
    } else {
      h.main.setData(bars.map(priceBar));
    }
    h.volume?.setData(bars.map(volumeBar));

    const histUp = toRgba(cssVar(el, "--up"), 0.5);
    const histDown = toRgba(cssVar(el, "--down"), 0.5);
    for (const [spec, series] of h.lines) {
      const result = byId.get(spec);
      lineKeys(spec).forEach((key, j) => {
        const values = result?.lines[key] ?? [];
        series[j]?.setData(
          raw.map((b, i) => {
            const v = values[i];
            if (v == null) return { time: time(b.t) } as WhitespaceData<Time>;
            return key === "histogram"
              ? { time: time(b.t), value: v, color: v >= 0 ? histUp : histDown }
              : { time: time(b.t), value: v };
          }),
        );
      });
    }
    const vp = view.ind.find((s) => s.startsWith("vp"));
    h.profile?.update((vp && byId.get(vp)?.profile) || [], {
      up: toRgba(cssVar(el, "--up"), 0.16),
      down: toRgba(cssVar(el, "--down"), 0.16),
      outline: toRgba(cssVar(el, "--text-secondary"), 0.8),
    });
    view.cmp.forEach((sym, i) => {
      const data = compareData[i]?.bars ?? [];
      h.compares.get(sym)?.setData(data.map((b) => ({ time: time(b.t), value: b.c })));
    });

    const color = toRgba(cssVar(el, "--text-secondary"));
    const events = intraday ? [] : (query.data?.events ?? []);
    const markers: SeriesMarker<Time>[] = [];
    for (const e of events) {
      const bar = bars[barAt(bars, Date.parse(`${e.t}T00:00:00Z`))];
      if (bar)
        markers.push({
          time: time(bar.t),
          position: "belowBar",
          shape: "circle",
          color,
          text: e.kind === "split" ? "S" : "D",
          size: 0.6,
        });
    }
    h.markers.setMarkers(markers);

    // Frame the window once per symbol and interval; rebuilt charts keep their range.
    const ts = h.chart.timeScale();
    const frameKey = `${symbol}:${interval.tf}:${view.win ?? ""}`;
    const last = bars.at(-1);
    if (!last) return;
    if (framed.current !== frameKey) {
      framed.current = frameKey;
      const months = view.win ?? interval.window;
      if (months) {
        const start = new Date(last.t);
        start.setUTCMonth(start.getUTCMonth() - months);
        ts.setVisibleRange({ from: time(start.getTime()), to: time(last.t) });
      } else ts.fitContent();
    } else if (savedRange.current) {
      ts.setVisibleLogicalRange(savedRange.current);
      savedRange.current = null;
    }
    // compareKey stands in for compareData (a new array every render).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structure, bars, raw, byId, compareKey, theme, heikin, view.type, view.win, intraday]);

  // EQ-14 keyboard: ←/→ scroll, +/- zoom, 1-7 intervals.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (ignoreKey(e)) return;
      const ts = handles.current?.chart.timeScale();
      const range = ts?.getVisibleLogicalRange();
      const digit = Number(e.key);
      if (Number.isInteger(digit) && digit >= 1 && digit <= INTERVALS.length) {
        const next = INTERVALS[digit - 1];
        if (next) onView({ tf: next.tf, win: undefined });
        e.preventDefault();
        return;
      }
      if (!ts || !range) return;
      const width = range.to - range.from;
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        const step = Math.max(1, Math.round(width * 0.1));
        ts.scrollToPosition(ts.scrollPosition() + (e.key === "ArrowLeft" ? -step : step), false);
        e.preventDefault();
      } else if (e.key === "+" || e.key === "=" || e.key === "-" || e.key === "_") {
        const factor = e.key === "-" || e.key === "_" ? 1.25 : 0.8;
        const next = Math.max(10, width * factor);
        ts.setVisibleLogicalRange({ from: range.to - next, to: range.to });
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onView]);

  const missing = query.data?.meta.missing_capabilities ?? [];
  const gate = intraday ? "bars.intraday" : "bars.daily";
  const providerId = query.data?.meta.provider;
  const source = providerId
    ? (providers.data?.find((p) => p.id === providerId)?.display_name ?? providerId)
    : null;

  const i = hover != null && hover >= 0 && hover < bars.length ? hover : bars.length - 1;
  const priceBar = bars[i];
  const ha = heikin ? byId.get("ha")?.lines : undefined;
  // Heikin-Ashi: the legend reads the candles drawn, not the traded prices.
  const haBar =
    ha && priceBar
      ? {
          ...priceBar,
          o: ha.open?.[i] ?? priceBar.o,
          h: ha.high?.[i] ?? priceBar.h,
          l: ha.low?.[i] ?? priceBar.l,
          c: ha.close?.[i] ?? priceBar.c,
        }
      : undefined;
  const bar = haBar ?? priceBar;
  const prevBar = i > 0 ? bars[i - 1] : undefined;
  const change = comparing
    ? priceBar && bars[firstVisible]
      ? priceBar.c / (bars[firstVisible]?.c ?? priceBar.c) - 1
      : null
    : priceBar && prevBar
      ? priceBar.c / prevBar.c - 1
      : null;
  const legendValue = (spec: string, key: string): string => {
    const v = byId.get(spec)?.lines[key]?.[Math.min(i, raw.length - 1)];
    if (v == null) return "—";
    return spec.startsWith("obv") ? formatCompact(v, 2) : formatNumber(v, 2);
  };
  const compareChange = (j: number): number | null => {
    const data = compareData[j]?.bars;
    if (!data?.length || !bar) return null;
    const first = bars[Math.min(firstVisible, bars.length - 1)];
    const base = first ? data[barAt(data, first.t)] : data[0];
    const at = data[barAt(data, bar.t)];
    return base && at ? at.c / base.c - 1 : null;
  };

  const addIndicator = (spec: string) => {
    if (view.ind.length >= MAX_INDICATORS) return;
    const next = canonical(spec);
    if (next && !view.ind.includes(next)) onView({ ind: [...view.ind, next] });
  };
  const removeIndicator = (spec: string) => onView({ ind: view.ind.filter((s) => s !== spec) });
  const replaceIndicator = (old: string, spec: string) => {
    const next = canonical(spec);
    if (!next) return;
    onView({
      ind: view.ind.map((s) => (s === old ? next : s)).filter((s, k, a) => a.indexOf(s) === k),
    });
  };

  return (
    <section
      aria-label={`${symbol} chart`}
      className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Interval" className="flex gap-0.5">
          {INTERVALS.map((iv, k) => (
            <Tooltip key={iv.tf} content={`Interval ${iv.label} (key ${k + 1})`}>
              <button
                type="button"
                role="tab"
                aria-selected={iv.tf === interval.tf}
                onClick={() => onView({ tf: iv.tf, win: undefined })}
                className={cn(
                  "h-7 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary",
                  iv.tf === interval.tf && "bg-hover font-medium text-primary",
                )}
              >
                {iv.label}
              </button>
            </Tooltip>
          ))}
        </div>
        <span aria-hidden className="mx-1 h-5 w-px bg-subtle" />
        <label className="flex items-center gap-1.5 text-dense text-secondary">
          <span className="sr-only">Chart type</span>
          <select
            value={view.type}
            onChange={(e) => onView({ type: e.target.value as ChartType })}
            className="h-7 rounded-button border border-subtle bg-surface px-2 text-dense text-primary"
          >
            {CHART_TYPES.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </select>
        </label>
        <IndicatorMenu
          active={view.ind}
          full={view.ind.length >= MAX_INDICATORS}
          metrics={metrics.data}
          onAdd={addIndicator}
        />
        <CompareInput
          symbol={symbol}
          compares={view.cmp}
          onAdd={(s) => onView({ cmp: cleanSymbols([...view.cmp, s], symbol) })}
        />
        <div className="ml-auto flex items-center gap-1">
          <button
            type="button"
            aria-pressed={showVolume}
            onClick={() => setPrefs({ volume: !showVolume })}
            className={cn(
              "h-7 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary",
              showVolume && "text-primary",
            )}
          >
            Volume
          </button>
          <button
            type="button"
            aria-pressed={table}
            onClick={() => setTable((t) => !t)}
            className={cn(
              "inline-flex h-7 items-center gap-1 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary",
              table && "bg-hover text-primary",
            )}
          >
            <Table2 aria-hidden className="size-3.5" />
            View as table
          </button>
        </div>
      </div>

      {(view.ind.length > 0 || view.cmp.length > 0) && (
        <ul aria-label="Chart overlays" className="flex flex-wrap gap-1.5">
          {view.ind.map((spec) => (
            <IndicatorChip
              key={spec}
              spec={spec}
              metric={metrics.data?.[indicatorDef(spec)?.metric ?? ""]}
              hidden={comparing && indicatorDef(spec)?.placement === "price"}
              onRemove={() => removeIndicator(spec)}
              onChange={(next) => replaceIndicator(spec, next)}
            />
          ))}
          {view.cmp.map((sym, k) => (
            <li
              key={sym}
              className="flex h-6 items-center gap-1.5 rounded-full border border-subtle pl-2 pr-1 text-dense text-secondary"
            >
              <span
                aria-hidden
                className="h-0.5 w-3 rounded-full"
                style={{ background: `var(${COMPARE_TOKENS[k] ?? "--cat-4"})` }}
              />
              <span className="font-mono text-primary">{sym}</span>
              {compareQueries[k]?.isError && <span className="text-tertiary">not found</span>}
              <button
                type="button"
                aria-label={`Remove ${sym} from compare`}
                onClick={() => onView({ cmp: view.cmp.filter((s) => s !== sym) })}
                className="grid size-4 place-items-center rounded-full hover:bg-hover"
              >
                <X aria-hidden className="size-3" />
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="relative" style={{ height: `${chartHeight(subPanes.length)}px` }}>
        <div ref={box} className="absolute inset-0" />
        {bar && !table && (
          <div
            className="pointer-events-none absolute left-1 top-1 z-10 flex max-w-[calc(100%-5rem)] flex-col gap-0.5 text-micro tnum"
            aria-hidden
          >
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-mono font-semibold text-primary">
                {symbol}
                {heikin ? " · HA" : ""}
              </span>
              <span className="text-tertiary">
                {formatter(intraday)(time(bar.t))}
                {intraday ? " ET" : ""}
              </span>
              <span className="text-secondary">O {formatNumber(bar.o, 2)}</span>
              <span className="text-secondary">H {formatNumber(bar.h, 2)}</span>
              <span className="text-secondary">L {formatNumber(bar.l, 2)}</span>
              <span className="text-primary">C {formatNumber(bar.c, 2)}</span>
              {change != null && <DeltaBadge value={change * 100} digits={2} />}
              <span className="text-tertiary">Vol {formatCompact(bar.v, 2)}</span>
            </div>
            {shownOverlays.map((spec, k) => (
              <span key={spec} className="flex items-center gap-1.5 text-secondary max-sm:hidden">
                <span
                  aria-hidden
                  className="h-0.5 w-3 rounded-full"
                  style={{ background: `var(${INDICATOR_TOKENS[k % INDICATOR_TOKENS.length]})` }}
                />
                {indicatorLabel(spec)}
                {!spec.startsWith("vp") && (
                  <span className="text-primary">
                    {lineKeys(spec)
                      .map((key) => legendValue(spec, key))
                      .join(" / ")}
                  </span>
                )}
              </span>
            ))}
            {view.cmp.map((sym, k) => {
              const ch = compareChange(k);
              return (
                <span key={sym} className="flex items-center gap-1.5 text-secondary">
                  <span
                    aria-hidden
                    className="h-0.5 w-3 rounded-full"
                    style={{ background: `var(${COMPARE_TOKENS[k] ?? "--cat-4"})` }}
                  />
                  <span className="font-mono">{sym}</span>
                  {ch != null ? <DeltaBadge value={ch * 100} digits={2} /> : <span>—</span>}
                </span>
              );
            })}
          </div>
        )}
        {!table &&
          subPanes.map((spec, n) => {
            const top = paneTops[n + 1]; // sub-panes follow the price pane in order
            if (top == null) return null;
            const k = view.ind
              .filter((s) => !comparing || indicatorDef(s)?.placement !== "price")
              .indexOf(spec);
            return (
              <div
                key={spec}
                aria-hidden
                className="pointer-events-none absolute left-1 z-10 flex items-center gap-1.5 text-micro tnum text-secondary"
                style={{ top: top + 4 }}
              >
                <span
                  className="h-0.5 w-3 rounded-full"
                  style={{ background: `var(${INDICATOR_TOKENS[k % INDICATOR_TOKENS.length]})` }}
                />
                {indicatorLabel(spec)}
                <span className="text-primary">
                  {lineKeys(spec)
                    .map((key) => legendValue(spec, key))
                    .join(" / ")}
                </span>
              </div>
            );
          })}
        {table && bars.length > 0 && (
          <div className="absolute inset-0 z-20 bg-surface">
            <BarsTable bars={raw} indicators={indicators} specs={view.ind} intraday={intraday} />
          </div>
        )}
        {failed ? (
          <ErrorState title="Chart unavailable" detail="This browser can't draw the chart." />
        ) : missing.includes(gate) && bars.length === 0 ? (
          <div className="absolute inset-0 z-20 grid place-items-center bg-surface p-4">
            <CapabilityGate
              missing
              capability={gate}
              reason={
                intraday
                  ? "Intraday bars need a provider with minute data."
                  : "Price history needs a daily bars provider."
              }
              unlockedBy={intraday ? INTRADAY : DAILY}
              onAddKey={(provider) =>
                void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} })
              }
            />
          </div>
        ) : query.isError ? (
          <div className="absolute inset-0 z-20 grid place-items-center bg-surface">
            <ErrorState
              title="Prices didn't load"
              detail="The price request failed."
              onRetry={() => void query.refetch()}
            />
          </div>
        ) : query.isPending ? (
          <Skeleton className="absolute inset-0 z-20 rounded-card" />
        ) : bars.length === 0 ? (
          <p className="absolute inset-0 z-20 grid place-items-center text-body text-tertiary">
            No prices for this interval yet.
          </p>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
        {query.data && (
          <FreshnessBadge
            freshness={freshness(query.data.meta, intraday && quote?.mode === "live")}
            {...(providerId ? { provider: { id: providerId, name: source ?? providerId } } : {})}
          />
        )}
        <span>Split-adjusted{comparing ? " · % change from the first visible bar" : ""}</span>
        {comparing && overlays.length > 0 && (
          <span>Price overlays are hidden while comparing.</span>
        )}
        <span className="ml-auto hidden md:inline">← → scroll · + − zoom · 1–7 interval</span>
      </div>
    </section>
  );
}

function IndicatorMenu({
  active,
  full,
  metrics,
  onAdd,
}: {
  active: readonly string[];
  full: boolean;
  metrics: Record<string, MetricDef> | undefined;
  onAdd: (spec: string) => void;
}) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          className="inline-flex h-7 items-center gap-1 rounded-button border border-subtle px-2 text-dense text-secondary hover:bg-hover hover:text-primary"
        >
          <Plus aria-hidden className="size-3.5" />
          Indicators
          <span className="tnum text-tertiary">
            {active.length}/{MAX_INDICATORS}
          </span>
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={4}
          className="z-50 min-w-56 rounded-card border border-subtle bg-elevated p-1 shadow-elevated"
        >
          {full && (
            <p className="px-2 py-1.5 text-micro text-tertiary">
              Six indicators at most. Remove one to add another.
            </p>
          )}
          {(["price", "pane"] as const).map((placement) => (
            <DropdownMenu.Group key={placement}>
              <DropdownMenu.Label className="px-2 pt-2 pb-1 text-micro uppercase tracking-wide text-tertiary">
                {placement === "price" ? "On price" : "Own pane"}
              </DropdownMenu.Label>
              {INDICATORS.filter((d) => d.placement === placement).map((d) => {
                const def = metrics?.[d.metric];
                const defaults = d.spec.split(":").slice(1).join(", ");
                return (
                  <DropdownMenu.Item
                    key={d.kind}
                    disabled={full}
                    onSelect={() => onAdd(d.spec)}
                    className="flex cursor-default items-center justify-between gap-4 rounded-button px-2 py-1.5 text-dense text-primary outline-none data-[disabled]:opacity-50 data-[highlighted]:bg-hover"
                  >
                    <span>{d.label}</span>
                    <span className="tnum text-micro text-tertiary">
                      {[def?.label !== d.label ? def?.label : null, defaults]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </DropdownMenu.Item>
                );
              })}
            </DropdownMenu.Group>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

function IndicatorChip({
  spec,
  metric,
  hidden,
  onRemove,
  onChange,
}: {
  spec: string;
  metric: MetricDef | undefined;
  hidden: boolean;
  onRemove: () => void;
  onChange: (spec: string) => void;
}) {
  const def = indicatorDef(spec);
  const [kind, ...values] = spec.split(":");
  const [draft, setDraft] = useState(values);
  const [open, setOpen] = useState(false);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onChange([kind, ...draft].join(":"));
    setOpen(false);
  };
  return (
    <li
      className={cn(
        "flex h-6 items-center gap-1 rounded-full border border-subtle pl-2 pr-1 text-dense text-secondary",
        hidden && "opacity-50",
      )}
    >
      <Tooltip
        content={
          metric ? (
            <span className="flex max-w-72 flex-col gap-1">
              <span>{metric.description}</span>
              <span className="font-mono text-micro text-tertiary">{metric.formula}</span>
            </span>
          ) : (
            indicatorLabel(spec)
          )
        }
      >
        <span tabIndex={0} className="text-primary">
          {indicatorLabel(spec)}
        </span>
      </Tooltip>
      {def && def.params.length > 0 && (
        <Popover.Root
          open={open}
          onOpenChange={(o) => {
            setOpen(o);
            if (o) setDraft(values);
          }}
        >
          <Popover.Trigger asChild>
            <button
              type="button"
              aria-label={`Edit ${indicatorLabel(spec)}`}
              className="grid size-4 place-items-center rounded-full hover:bg-hover"
            >
              <Settings2 aria-hidden className="size-3" />
            </button>
          </Popover.Trigger>
          <Popover.Portal>
            <Popover.Content
              align="start"
              sideOffset={4}
              className="z-50 rounded-card border border-subtle bg-elevated p-3 shadow-elevated"
            >
              <form onSubmit={submit} className="flex flex-col gap-2">
                {def.params.map((name, k) => (
                  <label
                    key={name}
                    className="flex items-center justify-between gap-3 text-dense text-secondary"
                  >
                    {name}
                    <input
                      type="number"
                      step={name === "Std devs" ? 0.5 : 1}
                      value={draft[k] ?? ""}
                      onChange={(e) =>
                        setDraft((d) => d.map((x, j) => (j === k ? e.target.value : x)))
                      }
                      className="tnum h-7 w-20 rounded-button border border-subtle bg-surface px-2 text-right text-primary"
                    />
                  </label>
                ))}
                <button
                  type="submit"
                  className="h-7 rounded-button bg-accent px-3 text-dense font-medium text-accent-contrast"
                >
                  Apply
                </button>
              </form>
            </Popover.Content>
          </Popover.Portal>
        </Popover.Root>
      )}
      <button
        type="button"
        aria-label={`Remove ${indicatorLabel(spec)}`}
        onClick={onRemove}
        className="grid size-4 place-items-center rounded-full hover:bg-hover"
      >
        <X aria-hidden className="size-3" />
      </button>
    </li>
  );
}

function CompareInput({
  symbol,
  compares,
  onAdd,
}: {
  symbol: string;
  compares: readonly string[];
  onAdd: (symbol: string) => void;
}) {
  const [value, setValue] = useState("");
  const full = compares.length >= MAX_COMPARE;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const s = cleanSymbols([value], symbol)[0];
    if (s) onAdd(s);
    setValue("");
  };
  return (
    <form onSubmit={submit} className="flex items-center gap-1">
      <label className="sr-only" htmlFor="compare-symbol">
        Compare with
      </label>
      <input
        id="compare-symbol"
        value={value}
        disabled={full}
        onChange={(e) => setValue(e.target.value)}
        placeholder={full ? "Five at most" : "Compare symbol"}
        autoComplete="off"
        spellCheck={false}
        className="h-7 w-36 rounded-button border border-subtle bg-surface px-2 font-mono text-dense text-primary uppercase placeholder:font-sans placeholder:normal-case placeholder:text-tertiary"
      />
    </form>
  );
}

interface Row {
  t: number;
  bar: ChartBar;
  index: number;
}

function BarsTable({
  bars,
  indicators,
  specs,
  intraday,
}: {
  bars: ChartBar[];
  indicators: Indicator[];
  specs: readonly string[];
  intraday: boolean;
}) {
  const rows = useMemo<Row[]>(
    () => bars.map((bar, index) => ({ t: bar.t, bar, index })).reverse(),
    [bars],
  );
  const columns = useMemo<ColumnDef<Row, unknown>[]>(() => {
    const fmt = formatter(intraday);
    const num = (
      id: string,
      header: string,
      get: (r: Row) => number | null | undefined,
      digits = 2,
    ): ColumnDef<Row, unknown> => ({
      id,
      header,
      accessorFn: (r) => get(r) ?? null,
      cell: (c) => {
        const v = c.getValue() as number | null;
        return (
          <span className="tnum">
            {v == null ? "—" : id === "v" ? formatCompact(v, 2) : formatNumber(v, digits)}
          </span>
        );
      },
    });
    const base: ColumnDef<Row, unknown>[] = [
      {
        id: "t",
        header: intraday ? "Time (ET)" : "Date",
        accessorFn: (r) => r.t,
        cell: (c) => fmt(time(c.getValue() as number)),
      },
      num("o", "Open", (r) => r.bar.o),
      num("h", "High", (r) => r.bar.h),
      num("l", "Low", (r) => r.bar.l),
      num("c", "Close", (r) => r.bar.c),
      num("v", "Volume", (r) => r.bar.v),
    ];
    for (const spec of specs) {
      const found = indicators.find((x) => x.id === spec);
      if (!found || spec.startsWith("vp")) continue;
      for (const key of lineKeys(spec)) {
        const header = key === "value" ? indicatorLabel(spec) : `${indicatorLabel(spec)} ${key}`;
        base.push(num(`${spec}:${key}`, header, (r) => found.lines[key]?.[r.index]));
      }
    }
    return base;
  }, [indicators, specs, intraday]);
  return (
    <DataTable
      label="Price history"
      columns={columns}
      data={rows}
      getRowId={(r) => String(r.t)}
      stickyFirstColumn
      className="h-full"
    />
  );
}
