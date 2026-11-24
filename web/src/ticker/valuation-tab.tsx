// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Valuation tab (EQ-30, EQ-32, EQ-33): multiples history with rolling 5-year bands and the
 * current percentile; the reverse DCF (growth the price implies); an interactive 3-stage
 * DCF with a WACC x terminal-growth sensitivity grid. History and defaults come from the API
 * (`cerno.quant.valuation`); the model reruns in the browser via the tested mirror `dcf.ts`.
 * Assumptions are saved per symbol in this browser.
 */
import { useNavigate } from "@tanstack/react-router";
import { RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  Skeleton,
  Slider,
  Tooltip,
  cn,
  formatCompact,
  formatNumber,
} from "@cerno/ui";

import { type DcfDefaults, type Multiple, useValuation } from "../lib/api/use-valuation";
import { useMetrics } from "../lib/api/use-security";
import { Segmented } from "./controls";
import {
  type DcfInputs,
  GROWTH_STEPS,
  MIN_SPREAD,
  WACC_STEPS,
  dcf,
  reverseDcf,
  sensitivity,
} from "./dcf";

type Window = "5y" | "10y";
const WINDOWS: readonly { id: Window; label: string }[] = [
  { id: "5y", label: "5Y" },
  { id: "10y", label: "10Y" },
];
const LABELS: Record<string, string> = {
  pe_hist: "P/E",
  ev_ebitda: "EV/EBITDA",
  ev_sales: "EV/Sales",
  p_fcf: "P/FCF",
};

export interface Assumptions {
  growth: number;
  margin: number;
  wacc: number;
  terminal: number;
}

interface DcfPrefs {
  bySymbol: Record<string, Assumptions>;
  set: (symbol: string, a: Assumptions | null) => void;
}

/** DCF assumptions per symbol, kept in this browser (EQ-33 "saved per user"). */
export const useDcfPrefs = create<DcfPrefs>()(
  persist(
    (set) => ({
      bySymbol: {},
      set: (symbol, a) =>
        set((s) => ({
          bySymbol: Object.fromEntries([
            ...Object.entries(s.bySymbol).filter(([k]) => k !== symbol),
            ...(a ? [[symbol, a] as const] : []),
          ]),
        })),
    }),
    {
      name: "cerno.dcf",
      storage: createJSONStorage(() => localStorage),
      partialize: ({ bySymbol }) => ({ bySymbol }),
    },
  ),
);

const pct = (v: number | null | undefined, digits = 1) =>
  v == null || Number.isNaN(v)
    ? "—"
    : `${v < 0 ? "−" : ""}${formatNumber(Math.abs(v) * 100, digits)}%`;
const times = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber(v, 1)}×`);
const usd = (v: number | null | undefined) =>
  v == null ? "—" : `${v < 0 ? "−" : ""}$${formatCompact(Math.abs(v), 2)}`;
const price = (v: number | null | undefined) =>
  v == null ? "—" : `${v < 0 ? "−" : ""}$${formatNumber(Math.abs(v), 2)}`;
const ordinal = (p: number) => {
  const n = Math.round(p * 100);
  const tens = n % 100;
  const ones = n % 10;
  const suffix =
    tens >= 11 && tens <= 13
      ? "th"
      : ones === 1
        ? "st"
        : ones === 2
          ? "nd"
          : ones === 3
            ? "rd"
            : "th";
  return `${n}${suffix}`;
};

const dateFmt = new Intl.DateTimeFormat("en-US", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

function MultipleChart({ m, window }: { m: Multiple; window: Window }) {
  const [hover, setHover] = useState<number | null>(null);
  const cutoff = useMemo(() => {
    const last = m.points.at(-1)?.date;
    if (!last) return "";
    const d = new Date(`${last}T00:00:00Z`);
    d.setUTCFullYear(d.getUTCFullYear() - (window === "5y" ? 5 : 10));
    return d.toISOString().slice(0, 10);
  }, [m.points, window]);
  const pts = m.points.filter((p) => p.date >= cutoff);
  const W = 520;
  const H = 150;
  const pad = { l: 4, r: 40, t: 8, b: 18 };
  const all = pts.flatMap((p) => [p.value, p.upper, p.lower]).filter((v): v is number => v != null);
  if (pts.length < 2 || all.length === 0)
    return <p className="py-10 text-center text-dense text-tertiary">Not enough history yet.</p>;
  const lo = Math.min(...all);
  const hi = Math.max(...all);
  const span = hi - lo || 1;
  const x = (i: number) => pad.l + (i / (pts.length - 1)) * (W - pad.l - pad.r);
  const y = (v: number) => pad.t + ((hi - v) / span) * (H - pad.t - pad.b);
  const path = (key: "value" | "mean" | "upper" | "lower") => {
    let d = "";
    let open = false;
    pts.forEach((p, i) => {
      const v = p[key];
      if (v == null) {
        open = false;
        return;
      }
      d += `${open ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      open = true;
    });
    return d;
  };
  const bandIdx = pts
    .map((p, i) => (p.upper != null && p.lower != null ? i : -1))
    .filter((i) => i >= 0);
  const band =
    bandIdx.length > 1
      ? `M${bandIdx.map((i) => `${x(i).toFixed(1)},${y(pts[i]?.upper ?? 0).toFixed(1)}`).join("L")}L${[
          ...bandIdx,
        ]
          .reverse()
          .map((i) => `${x(i).toFixed(1)},${y(pts[i]?.lower ?? 0).toFixed(1)}`)
          .join("L")}Z`
      : "";
  const shown = hover != null ? pts[hover] : pts.at(-1);
  const years = [...new Set(pts.map((p) => p.date.slice(0, 4)))];
  const ticks = years
    .map((yr) => pts.findIndex((p) => p.date.startsWith(yr)))
    .filter((i, k) => i > 0 && k % (window === "10y" ? 2 : 1) === 0);
  return (
    <div className="flex flex-col gap-1">
      <div className="flex h-4 items-center gap-3 text-micro text-tertiary tnum">
        {shown && (
          <>
            <span>{dateFmt.format(new Date(`${shown.date}T00:00:00Z`))}</span>
            <span className="text-primary">{times(shown.value)}</span>
            {shown.mean != null && <span>mean {times(shown.mean)}</span>}
            {shown.lower != null && shown.upper != null && (
              <span className="max-sm:hidden">
                ±1σ {times(shown.lower)}–{times(shown.upper)}
              </span>
            )}
          </>
        )}
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full touch-none"
        role="img"
        aria-label={`${LABELS[m.id] ?? m.id} history, ${window === "5y" ? "5" : "10"} years, now ${times(m.current)}`}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          const fx = ((e.clientX - r.left) / r.width) * W;
          const i = Math.round(((fx - pad.l) / (W - pad.l - pad.r)) * (pts.length - 1));
          setHover(Math.max(0, Math.min(pts.length - 1, i)));
        }}
        onPointerLeave={() => setHover(null)}
      >
        {band && <path d={band} className="fill-cat-1" opacity={0.12} />}
        <path
          d={path("upper")}
          fill="none"
          className="stroke-cat-1"
          strokeOpacity={0.35}
          strokeWidth={1}
        />
        <path
          d={path("lower")}
          fill="none"
          className="stroke-cat-1"
          strokeOpacity={0.35}
          strokeWidth={1}
        />
        <path
          d={path("mean")}
          fill="none"
          className="stroke-secondary"
          strokeWidth={1}
          strokeDasharray="4 3"
        />
        <path d={path("value")} fill="none" className="stroke-primary" strokeWidth={1.6} />
        {[hi, (hi + lo) / 2, lo].map((v) => (
          <text
            key={v}
            x={W - pad.r + 6}
            y={y(v) + 3}
            className="fill-tertiary text-[10px] tabular-nums"
          >
            {times(v)}
          </text>
        ))}
        {ticks.map((i) => (
          <text
            key={i}
            x={x(i)}
            y={H - 4}
            textAnchor="middle"
            className="fill-tertiary text-[10px] tabular-nums"
          >
            {pts[i]?.date.slice(0, 4)}
          </text>
        ))}
        {hover != null && (
          <line
            x1={x(hover)}
            x2={x(hover)}
            y1={pad.t}
            y2={H - pad.b}
            className="stroke-strong"
            strokeWidth={1}
          />
        )}
        {pts.at(-1)?.value != null && (
          <circle
            cx={x(pts.length - 1)}
            cy={y(pts.at(-1)?.value ?? 0)}
            r={3}
            className="fill-primary"
          />
        )}
      </svg>
    </div>
  );
}

function MultipleCard({ m, window }: { m: Multiple; window: Window }) {
  const metrics = useMetrics();
  const def = metrics.data?.[m.id];
  const band = metrics.data?.multiple_band;
  const pctl = window === "5y" ? m.percentile_5y : m.percentile_10y;
  const mean = m.points.at(-1)?.mean ?? null;
  const vsMean = m.current != null && mean ? m.current / mean - 1 : null;
  return (
    <article
      className="flex flex-col gap-2 rounded-card border border-subtle p-3"
      aria-label={LABELS[m.id] ?? m.id}
    >
      <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <Tooltip content={def ? `${def.description} ${def.formula}` : (LABELS[m.id] ?? m.id)}>
          <h3 className="text-dense font-medium text-secondary underline decoration-subtle decoration-dotted underline-offset-4">
            {LABELS[m.id] ?? m.id}
          </h3>
        </Tooltip>
        <span className="text-section font-semibold text-primary tnum">{times(m.current)}</span>
        {pctl != null && (
          <Tooltip
            content={
              metrics.data?.multiple_percentile?.description ??
              "Share of the window at or below today"
            }
          >
            <span className="rounded-chip bg-hover px-1.5 py-0.5 text-micro text-secondary">
              {ordinal(pctl)} percentile · {window === "5y" ? "5Y" : "10Y"}
            </span>
          </Tooltip>
        )}
        {vsMean != null && (
          <Tooltip content={band ? `${band.description} ${band.formula}` : "Rolling 5-year mean"}>
            <span className="text-micro text-tertiary tnum">
              {vsMean >= 0 ? "▲" : "▼"} {pct(Math.abs(vsMean), 0)} {vsMean >= 0 ? "above" : "below"}{" "}
              5-yr mean
            </span>
          </Tooltip>
        )}
      </header>
      <MultipleChart m={m} window={window} />
    </article>
  );
}

function defaults(d: DcfDefaults): Assumptions | null {
  if (d.margin == null) return null;
  return { growth: d.growth, margin: d.margin, wacc: d.wacc, terminal: d.terminal_growth };
}

function Sensitivity({ x, current }: { x: DcfInputs; current: number | null }) {
  const waccs = WACC_STEPS.map((s) => x.wacc + s);
  const growths = GROWTH_STEPS.map((s) => x.terminal_growth + s);
  const grid = sensitivity(x, waccs, growths);
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-dense tnum">
        <caption className="mb-2 text-left text-micro text-tertiary">
          Value per share: WACC (rows) × terminal growth (columns)
        </caption>
        <thead>
          <tr className="text-micro text-tertiary">
            <th scope="col" className="px-2 py-1 text-left font-normal">
              WACC
            </th>
            {growths.map((g) => (
              <th key={g} scope="col" className="px-2 py-1 text-right font-normal">
                g {pct(g, 2)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {grid.map((row, i) => (
            <tr key={waccs[i]} className="h-row border-t border-subtle">
              <th scope="row" className="px-2 py-0 text-left font-normal text-tertiary">
                {pct(waccs[i], 2)}
              </th>
              {row.map((v, j) => {
                const center = i === 2 && j === 2;
                const up = v != null && current != null ? v / current - 1 : null;
                return (
                  <td
                    key={growths[j]}
                    className={cn(
                      "px-2 py-0 text-right",
                      center && "rounded-chip outline outline-1 outline-accent",
                      up == null ? "text-tertiary" : up >= 0 ? "text-up" : "text-down",
                    )}
                  >
                    {up != null && (
                      <span aria-hidden className="mr-0.5 text-[9px]">
                        {up >= 0 ? "▲" : "▼"}
                      </span>
                    )}
                    {v == null ? "n/a" : price(v)}
                    {up != null && (
                      <span className="sr-only">
                        , {up >= 0 ? "above" : "below"} the price by {pct(Math.abs(up), 0)}
                      </span>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Dcf({
  symbol,
  d,
  currentPrice,
  ev,
  rfMissing,
}: {
  symbol: string;
  d: DcfDefaults;
  currentPrice: number | null;
  ev: number | null;
  rfMissing: boolean;
}) {
  const navigate = useNavigate();
  const metrics = useMetrics();
  const saved = useDcfPrefs((s) => s.bySymbol[symbol]);
  const save = useDcfPrefs((s) => s.set);
  const base = defaults(d);
  const a = saved ?? base;
  if (!a || d.revenue == null || d.shares == null)
    return (
      <EmptyState
        title="Not enough filed data for a DCF"
        description="The model needs revenue, operating cash flow and shares outstanding from the company's filings."
      />
    );
  const update = (patch: Partial<Assumptions>) => {
    const next = { ...a, ...patch };
    if (next.wacc - next.terminal < MIN_SPREAD) next.terminal = next.wacc - MIN_SPREAD;
    save(symbol, next);
  };
  const x: DcfInputs = {
    revenue: d.revenue,
    growth: a.growth,
    margin: a.margin,
    wacc: a.wacc,
    terminal_growth: a.terminal,
    debt: d.debt,
    cash: d.cash,
    shares: d.shares,
  };
  const r = dcf(x);
  const upside = r && currentPrice ? r.per_share / currentPrice - 1 : null;
  const implied = ev != null && d.fcff != null ? reverseDcf(ev, d.fcff, a.wacc, a.terminal) : null;
  const def = (id: string) => metrics.data?.[id];
  const wacc = def("wacc");
  const dcfDef = def("dcf_value");
  const rev = def("reverse_dcf_growth");
  const edited = saved != null;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <section
        aria-label="DCF assumptions"
        className="flex flex-col gap-4 rounded-card border border-subtle p-4"
      >
        <header className="flex items-center justify-between gap-2">
          <h3 className="text-body font-medium text-primary">Your assumptions</h3>
          <button
            type="button"
            disabled={!edited}
            onClick={() => save(symbol, null)}
            className="inline-flex h-7 items-center gap-1.5 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary disabled:opacity-40 disabled:hover:bg-transparent"
          >
            <RotateCcw aria-hidden className="size-3.5" />
            Reset
          </button>
        </header>
        <Slider
          label="Revenue growth, years 1–5"
          value={a.growth}
          min={-0.1}
          max={0.4}
          step={0.0025}
          onChange={(growth) => update({ growth })}
          format={(v) => pct(v)}
          mark={
            d.growth_5y != null && d.growth_5y >= -0.1 && d.growth_5y <= 0.4
              ? { value: d.growth_5y, label: "5-yr history" }
              : undefined
          }
          hint="Fades to terminal growth over years 6–10"
        />
        <Slider
          label="Free cash flow margin"
          value={a.margin}
          min={-0.1}
          max={0.6}
          step={0.0025}
          onChange={(margin) => update({ margin })}
          format={(v) => pct(v)}
          mark={
            base && base.margin >= -0.1 && base.margin <= 0.6
              ? { value: base.margin, label: "TTM" }
              : undefined
          }
        />
        <Slider
          label="Discount rate (WACC)"
          value={a.wacc}
          min={0.04}
          max={0.16}
          step={0.0025}
          onChange={(w) => update({ wacc: w })}
          format={(v) => pct(v, 2)}
          mark={base ? { value: base.wacc, label: "Computed" } : undefined}
        />
        <Slider
          label="Terminal growth"
          value={a.terminal}
          min={0}
          max={0.04}
          step={0.0025}
          onChange={(terminal) => update({ terminal: Math.min(terminal, a.wacc - MIN_SPREAD) })}
          format={(v) => pct(v, 2)}
          mark={base ? { value: base.terminal, label: "Default" } : undefined}
        />
        <details className="text-dense text-secondary">
          <summary className="cursor-pointer text-micro text-tertiary hover:text-secondary">
            How the computed WACC is built
          </summary>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-micro tnum">
            <dt>10-year Treasury</dt>
            <dd className="text-right">
              {pct(d.risk_free, 2)}
              {d.risk_free_source === "default" && " (default)"}
            </dd>
            <dt>Beta (2-yr weekly, shrunk)</dt>
            <dd className="text-right">{formatNumber(d.beta, 2)}</dd>
            <dt>Equity risk premium</dt>
            <dd className="text-right">{pct(d.erp, 1)}</dd>
            <dt>Cost of debt</dt>
            <dd className="text-right">{pct(d.cost_of_debt, 2)}</dd>
            <dt>Tax rate</dt>
            <dd className="text-right">{pct(d.tax_rate, 1)}</dd>
            <dt>Debt · cash</dt>
            <dd className="text-right">
              {usd(d.debt)} · {usd(d.cash)}
            </dd>
          </dl>
          {wacc && <p className="mt-2 text-micro text-tertiary">{wacc.formula}</p>}
          {rfMissing && (
            <p className="mt-2 text-micro text-tertiary">
              The 10-year yield is a default.{" "}
              <button
                type="button"
                className="text-accent underline-offset-2 hover:underline"
                onClick={() =>
                  void navigate({ to: "/setup", search: { step: "keys", provider: "fred" } })
                }
              >
                Add a free FRED key
              </button>{" "}
              for the live rate.
            </p>
          )}
        </details>
      </section>

      <div className="flex min-w-0 flex-col gap-4">
        <section
          aria-label="DCF result"
          className="flex flex-col gap-3 rounded-card border border-subtle p-4"
        >
          <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
            <div>
              <Tooltip content={dcfDef ? `${dcfDef.description} ${dcfDef.formula}` : "DCF value"}>
                <p className="text-micro text-tertiary underline decoration-subtle decoration-dotted underline-offset-4">
                  Value per share
                </p>
              </Tooltip>
              <p className="text-display font-semibold text-primary tnum">
                {r ? price(r.per_share) : "—"}
              </p>
            </div>
            <div>
              <p className="text-micro text-tertiary">Last close</p>
              <p className="text-section text-secondary tnum">{price(currentPrice)}</p>
            </div>
            {upside != null && (
              <div>
                <p className="text-micro text-tertiary">{upside >= 0 ? "Upside" : "Downside"}</p>
                <p
                  className={cn(
                    "text-section font-medium tnum",
                    upside >= 0 ? "text-up" : "text-down",
                  )}
                >
                  {upside >= 0 ? "▲ +" : "▼ "}
                  {pct(upside)}
                </p>
              </div>
            )}
            {r && (
              <div className="text-micro text-tertiary tnum">
                <p>Enterprise value {usd(r.enterprise_value)}</p>
                <p>Terminal value {pct(r.terminal_share, 0)} of it</p>
              </div>
            )}
          </div>
          {!r && (
            <p className="text-dense text-warn">
              The discount rate must exceed terminal growth by at least 0.5 points.
            </p>
          )}
          <Sensitivity x={x} current={currentPrice} />
        </section>

        <section
          aria-label="Reverse DCF"
          className="flex flex-col gap-3 rounded-card border border-subtle p-4"
        >
          <Tooltip content={rev ? `${rev.description} ${rev.formula}` : "Reverse DCF"}>
            <h3 className="w-fit text-body font-medium text-primary underline decoration-subtle decoration-dotted underline-offset-4">
              What the price implies
            </h3>
          </Tooltip>
          {implied != null ? (
            <p className="text-body text-secondary">
              At the last close of {price(currentPrice)}, the market prices in{" "}
              <strong className="font-semibold text-primary tnum">{pct(implied)}</strong> a year
              free cash flow growth for ten years, at a {pct(a.wacc, 2)} discount rate and{" "}
              {pct(a.terminal, 2)} terminal growth.
            </p>
          ) : (
            <p className="text-dense text-tertiary">
              {d.fcff != null && d.fcff <= 0
                ? "Free cash flow over the last twelve months is negative, so no growth rate can be implied."
                : "No growth rate between −50% and +100% a year matches today's price."}
            </p>
          )}
          <ExpectationBars implied={implied} history={d.growth_5y} yours={a.growth} />
        </section>
      </div>
    </div>
  );
}

/** Implied expectations panel (methodology §8): implied vs historical vs your growth. */
function ExpectationBars({
  implied,
  history,
  yours,
}: {
  implied: number | null;
  history: number | null;
  yours: number;
}) {
  const rows = [
    { label: "Implied by the price (FCF, 10 yrs)", value: implied, tone: "bg-cat-1" },
    { label: "Revenue growth, last 5 yrs", value: history, tone: "bg-cat-3" },
    { label: "Your assumption (revenue, yrs 1–5)", value: yours, tone: "bg-accent" },
    { label: "Consensus (needs an estimates provider)", value: null, tone: "bg-tertiary" },
  ];
  const max = Math.max(0.05, ...rows.map((r) => Math.abs(r.value ?? 0)));
  return (
    <dl className="flex flex-col gap-2 text-dense">
      {rows.map((r) => (
        <div
          key={r.label}
          className="grid grid-cols-[minmax(0,1fr)_4rem] items-center gap-3 sm:grid-cols-[minmax(0,17rem)_1fr_4rem]"
        >
          <dt className="text-secondary">{r.label}</dt>
          <dd aria-hidden className="relative h-2 rounded-full bg-hover max-sm:hidden">
            {r.value != null && (
              <span
                className={cn(
                  "absolute top-0 h-2 rounded-full",
                  r.tone,
                  r.value < 0 && "opacity-60",
                )}
                style={{ width: `${(Math.abs(r.value) / max) * 100}%` }}
              />
            )}
          </dd>
          <dd className="text-right text-primary tnum">
            {r.value != null ? pct(r.value) : <span className="text-tertiary">—</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function ValuationTab({ symbol, isFund }: { symbol: string; isFund: boolean }) {
  const navigate = useNavigate();
  const query = useValuation(symbol);
  const [window, setWindow] = useState<Window>("5y");
  const data = query.data?.data;
  const missing = query.data?.meta?.missing_capabilities ?? [];
  const hasHistory = data?.multiples.some((m) => m.points.length > 1) ?? false;

  if (isFund)
    return (
      <EmptyState
        title="Funds aren't valued on company multiples"
        description="ETFs hold many companies; their P/E or DCF would need each holding's filings."
      />
    );
  if (query.isPending)
    return (
      <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading valuation">
        <div className="grid gap-4 lg:grid-cols-2">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-56 w-full rounded-card" />
          ))}
        </div>
        <Skeleton className="h-96 w-full rounded-card" />
      </div>
    );
  if (query.isError || !data)
    return (
      <ErrorState
        title="Valuation didn't load"
        detail="The request failed. Settings → Data health shows provider status."
        onRetry={() => void query.refetch()}
      />
    );
  const gateFor = (cap: string) => missing.includes(cap) && !hasHistory;
  if (gateFor("fundamentals.facts_asreported") || gateFor("bars.daily"))
    return (
      <CapabilityGate
        missing
        capability={missing.includes("bars.daily") ? "bars.daily" : "fundamentals.facts_asreported"}
        reason="Valuation needs daily prices and the company's filings (SEC EDGAR is free; add a contact email)."
        unlockedBy={[
          { id: "sec_edgar", name: "SEC EDGAR", note: "free, email only" },
          { id: "tiingo", name: "Tiingo", note: "free key" },
        ]}
        onAddKey={(provider) =>
          void navigate({
            to: "/setup",
            search: { step: "keys", provider: provider ?? "sec_edgar" },
          })
        }
      />
    );

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-label="Valuation multiples"
        className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
      >
        <header className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-body font-medium text-primary">Multiples vs their own history</h2>
            <p className="text-micro text-tertiary">
              Weekly, trailing twelve months, from figures as first reported. Shaded: rolling 5-year
              mean ± 1σ.
            </p>
          </div>
          <Segmented label="History window" options={WINDOWS} value={window} onChange={setWindow} />
        </header>
        {hasHistory ? (
          <div className="grid gap-3 lg:grid-cols-2">
            {data.multiples.map((m) => (
              <MultipleCard key={m.id} m={m} window={window} />
            ))}
          </div>
        ) : (
          <EmptyState
            title="No multiples history yet"
            description="Prices and filings are still loading, or the company has no positive earnings, sales or cash flow to divide by."
          />
        )}
      </section>

      <section
        aria-label="Discounted cash flow"
        className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
      >
        <header>
          <h2 className="text-body font-medium text-primary">Discounted cash flow</h2>
          <p className="text-micro text-tertiary">
            Three stages: your growth for five years, a linear fade to terminal growth over the next
            five, then a growing perpetuity. Assumptions are saved in this browser.
          </p>
        </header>
        {data.dcf ? (
          <Dcf
            symbol={data.symbol}
            d={data.dcf}
            currentPrice={data.price ?? null}
            ev={data.enterprise_value ?? null}
            rfMissing={data.dcf.risk_free_source === "default"}
          />
        ) : (
          <EmptyState
            title="No DCF inputs"
            description="Filings for this company haven't loaded."
          />
        )}
      </section>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
        {data.as_of && (
          <FreshnessBadge freshness={{ kind: "asof", at: new Date(`${data.as_of}T21:00:00Z`) }} />
        )}
        <span>
          Prices to {data.as_of ?? "—"} · history from {data.history_from ?? "—"}
        </span>
        <span>Research only, not advice.</span>
      </div>
    </div>
  );
}
