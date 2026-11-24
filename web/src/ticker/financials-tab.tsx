// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Financials tab (EQ-20..24): income statement, balance sheet and cash flow from SEC filings,
 * annual / quarterly / TTM, ten periods with a sticky item column; per row a sparkline and
 * YoY, and on click a bar chart with the margin overlay. Common-size and as-first-reported
 * views; CSV/XLSX export. Ratios come from the API (`cerno.quant.statements`).
 */
import { useNavigate } from "@tanstack/react-router";
import { ChevronDown, ChevronRight, Download, X } from "lucide-react";
import { Fragment, useMemo } from "react";

import {
  CapabilityGate,
  DeltaBadge,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  Skeleton,
  Sparkline,
  Tooltip,
  cn,
  formatCompact,
  formatNumber,
} from "@cerno/ui";

import { useProviders } from "../lib/api/use-providers";
import {
  type FundamentalCell,
  type FundamentalRow,
  type FundamentalsTable,
  type Statement,
  type View,
  exportUrl,
  useFundamentals,
} from "../lib/api/use-fundamentals";
import { useMetrics } from "../lib/api/use-security";
import type { FinancialsView } from "./financials-view";

export const STATEMENTS: readonly { id: Statement; label: string }[] = [
  { id: "income", label: "Income statement" },
  { id: "balance", label: "Balance sheet" },
  { id: "cash_flow", label: "Cash flow" },
];
export const PERIODS: readonly { id: View; label: string }[] = [
  { id: "annual", label: "Annual" },
  { id: "quarterly", label: "Quarterly" },
  { id: "ttm", label: "TTM" },
];
const PERIOD_COUNT = 10;

const month = new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" });
const longDate = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });

function periodLabel(end: string, period: View): { top: string; sub: string } {
  const d = new Date(`${end}T00:00:00Z`);
  const year = d.getUTCFullYear();
  if (period === "annual") return { top: `FY ${year}`, sub: `${month.format(d)} ${year}` };
  return {
    top: `${month.format(d)} ’${String(year).slice(2)}`,
    sub: period === "ttm" ? "TTM" : "Quarter",
  };
}

function formatValue(value: number, unit: string): string {
  if (unit === "USD") return `${value < 0 ? "−" : ""}$${formatCompact(Math.abs(value), 2)}`;
  if (unit === "USD/shares") return `${value < 0 ? "−" : ""}$${formatNumber(Math.abs(value), 2)}`;
  return formatCompact(value, 2);
}

function formatShare(value: number | null | undefined): string {
  return value == null ? "—" : `${formatNumber(value * 100, 1)}%`;
}

function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="flex rounded-button border border-subtle p-0.5"
    >
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={o.id === value}
          onClick={() => onChange(o.id)}
          className={cn(
            "h-6 rounded-chip px-2.5 text-dense text-secondary hover:text-primary",
            o.id === value && "bg-hover font-medium text-primary",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Toggle({
  pressed,
  onChange,
  children,
  hint,
}: {
  pressed: boolean;
  onChange: (pressed: boolean) => void;
  children: string;
  hint: string;
}) {
  return (
    <Tooltip content={hint}>
      <button
        type="button"
        aria-pressed={pressed}
        onClick={() => onChange(!pressed)}
        className={cn(
          "inline-flex h-7 items-center gap-1.5 rounded-button border border-subtle px-2.5 text-dense text-secondary hover:text-primary",
          pressed && "border-strong bg-hover text-primary",
        )}
      >
        <span
          aria-hidden
          className={cn(
            "size-2 rounded-full border border-strong",
            pressed && "border-accent bg-accent",
          )}
        />
        {children}
      </button>
    </Tooltip>
  );
}

function CellDetail({ cell, yoy }: { cell: FundamentalCell; yoy: number | null | undefined }) {
  return (
    <span className="flex max-w-80 flex-col gap-0.5 text-micro">
      <span>
        {cell.form ?? "Filing"} filed {longDate.format(new Date(cell.filed_at))}
        {cell.accession ? ` · ${cell.accession}` : ""}
      </span>
      <span className="font-mono text-tertiary">
        {cell.derived ? "Derived from other reported values" : cell.source}
      </span>
      {cell.restated && (
        <span>
          Restated: first reported {longDate.format(new Date(cell.first_filed_at))}. Turn on “As
          first reported” to see the original.
        </span>
      )}
      {yoy != null && <span>YoY {formatShare(yoy)}</span>}
    </span>
  );
}

/** EQ-21 bar chart: values oldest to newest, with the common-size line as the margin. */
function RowChart({
  row,
  ends,
  period,
  baseLabel,
}: {
  row: FundamentalRow;
  ends: string[];
  period: View;
  baseLabel: string;
}) {
  const points = row.values
    .map((c, i) => ({
      end: ends[i] ?? "",
      value: c?.value ?? null,
      margin: row.common_size[i] ?? null,
    }))
    .reverse();
  const W = 760;
  const H = 220;
  const pad = { l: 8, r: 44, t: 22, b: 30 };
  const values = points.map((p) => p.value ?? 0);
  const max = Math.max(0, ...values);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const plotH = H - pad.t - pad.b;
  const y = (v: number) => pad.t + ((max - v) / span) * plotH;
  const slot = (W - pad.l - pad.r) / Math.max(points.length, 1);
  const barW = Math.min(46, slot * 0.6);
  const margins = points.map((p) => p.margin).filter((m): m is number => m != null);
  const mMax = Math.max(...margins, 0);
  const mMin = Math.min(...margins, 0);
  const mSpan = mMax - mMin || 1;
  const my = (m: number) => pad.t + ((mMax - m) / mSpan) * plotH;
  const line = points
    .map((p, i) => (p.margin == null ? null : `${pad.l + slot * (i + 0.5)},${my(p.margin)}`))
    .filter(Boolean)
    .join(" ");
  const showMargin =
    row.unit === "USD" &&
    margins.length > 1 &&
    mMax - mMin > 1e-9 &&
    margins.some((m) => Math.abs(m - 1) > 1e-9);
  const newest = points.at(-1);
  return (
    <figure className="flex flex-col gap-2">
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 text-micro text-secondary">
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="size-2.5 rounded-chip bg-cat-1" />
          {row.label}
        </span>
        {showMargin && (
          <span className="flex items-center gap-1.5">
            <span aria-hidden className="h-0.5 w-3 rounded-full bg-cat-3" />
            {baseLabel} (right axis)
          </span>
        )}
      </figcaption>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-56 w-full min-w-[36rem]"
        role="img"
        aria-label={`${row.label} by ${period === "annual" ? "year" : "quarter"}${
          newest?.value != null ? `, latest ${formatValue(newest.value, row.unit)}` : ""
        }`}
      >
        <line x1={pad.l} x2={W - pad.r} y1={y(0)} y2={y(0)} className="stroke-subtle" />
        {points.map((p, i) => {
          if (p.value == null) return null;
          const x = pad.l + slot * (i + 0.5) - barW / 2;
          const top = Math.min(y(p.value), y(0));
          const h = Math.max(1, Math.abs(y(p.value) - y(0)));
          return (
            <g key={p.end}>
              <rect
                x={x}
                y={top}
                width={barW}
                height={h}
                rx={2}
                className={p.value < 0 ? "fill-down" : "fill-cat-1"}
                opacity={0.85}
              />
              <text
                x={x + barW / 2}
                y={p.value < 0 ? top + h + 11 : top - 5}
                textAnchor="middle"
                className="fill-secondary text-[10px] tabular-nums"
              >
                {formatValue(p.value, row.unit)}
              </text>
            </g>
          );
        })}
        {points.map((p, i) => (
          <text
            key={`x-${p.end}`}
            x={pad.l + slot * (i + 0.5)}
            y={H - 10}
            textAnchor="middle"
            className="fill-tertiary text-[10px]"
          >
            {periodLabel(p.end, period).top}
          </text>
        ))}
        {showMargin && (
          <>
            <polyline points={line} fill="none" strokeWidth={2} className="stroke-cat-3" />
            {points.map((p, i) =>
              p.margin == null ? null : (
                <circle
                  key={`m-${p.end}`}
                  cx={pad.l + slot * (i + 0.5)}
                  cy={my(p.margin)}
                  r={3}
                  className="fill-cat-3"
                />
              ),
            )}
            {[mMax, mMin].map((m) => (
              <text
                key={`ma-${m}`}
                x={W - pad.r + 6}
                y={my(m) + 3}
                className="fill-tertiary text-[10px] tabular-nums"
              >
                {formatShare(m)}
              </text>
            ))}
          </>
        )}
      </svg>
    </figure>
  );
}

function Table({
  table,
  view,
  onView,
  units,
}: {
  table: FundamentalsTable;
  view: FinancialsView;
  onView: (patch: Partial<FinancialsView>) => void;
  units: string;
}) {
  const ends = table.periods.map((p) => p.end);
  const baseLabel = view.statement === "balance" ? "% of total assets" : "% of revenue";
  return (
    <div className="overflow-x-auto rounded-card border border-subtle">
      <table className="w-full min-w-[56rem] border-collapse text-dense tnum">
        <caption className="sr-only">
          {STATEMENTS.find((s) => s.id === view.statement)?.label}, {view.period}, {units}
        </caption>
        <thead>
          <tr className="border-b border-subtle text-micro text-tertiary">
            <th
              scope="col"
              className="sticky left-0 z-10 bg-surface px-3 py-2 text-left font-medium"
            >
              Item
            </th>
            <th scope="col" className="px-2 py-2 text-left font-medium">
              Trend
            </th>
            <th scope="col" className="px-2 py-2 text-right font-medium">
              YoY
            </th>
            {table.periods.map((p) => {
              const l = periodLabel(p.end, view.period);
              return (
                <th key={p.end} scope="col" className="px-3 py-2 text-right font-medium">
                  <span className="block text-secondary">{l.top}</span>
                  <span className="block font-normal">{l.sub}</span>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row) => {
            const open = view.row === row.item;
            const series = [...row.values]
              .reverse()
              .map((c) => c?.value)
              .filter((v): v is number => v != null);
            const ratio = view.common && row.unit === "USD";
            return (
              <Fragment key={row.item}>
                <tr
                  tabIndex={0}
                  aria-expanded={open}
                  onClick={() => onView({ row: open ? undefined : row.item })}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onView({ row: open ? undefined : row.item });
                    }
                  }}
                  className={cn(
                    "group cursor-pointer border-b border-subtle outline-none hover:bg-hover focus-visible:bg-hover",
                    open && "bg-hover",
                  )}
                >
                  <th
                    scope="row"
                    className="sticky left-0 z-10 min-w-36 bg-surface px-3 py-1.5 text-left font-normal text-primary sm:min-w-56 group-hover:bg-hover group-focus-visible:bg-hover"
                  >
                    <span className="flex items-center gap-1.5">
                      {open ? (
                        <ChevronDown aria-hidden className="size-3.5 text-tertiary" />
                      ) : (
                        <ChevronRight aria-hidden className="size-3.5 text-tertiary" />
                      )}
                      {row.note ? (
                        <Tooltip content={row.note}>
                          <span className="underline decoration-subtle decoration-dotted underline-offset-4">
                            {row.label}
                          </span>
                        </Tooltip>
                      ) : (
                        row.label
                      )}
                    </span>
                  </th>
                  <td className="px-2 py-1.5">
                    {series.length > 1 ? (
                      <Sparkline
                        values={series}
                        width={64}
                        height={18}
                        label={`${row.label} trend`}
                      />
                    ) : null}
                  </td>
                  <td className="px-2 py-1.5 text-right">
                    {row.yoy[0] != null ? (
                      <DeltaBadge value={row.yoy[0] * 100} digits={1} />
                    ) : (
                      <span className="text-tertiary">—</span>
                    )}
                  </td>
                  {row.values.map((cell, i) => (
                    <td
                      key={ends[i]}
                      className={cn(
                        "whitespace-nowrap px-3 py-1.5 text-right text-primary",
                        cell?.derived && view.period !== "ttm" && "italic text-secondary",
                      )}
                    >
                      {cell ? (
                        <Tooltip content={<CellDetail cell={cell} yoy={row.yoy[i]} />}>
                          <span tabIndex={-1} className="inline-flex items-baseline gap-0.5">
                            {ratio
                              ? formatShare(row.common_size[i])
                              : formatValue(cell.value, row.unit)}
                            {cell.restated && (
                              <sup aria-label="restated" className="text-[9px] text-warn">
                                R
                              </sup>
                            )}
                          </span>
                        </Tooltip>
                      ) : (
                        <span className="text-tertiary">—</span>
                      )}
                    </td>
                  ))}
                </tr>
                {open && (
                  <tr className="border-b border-subtle">
                    <td colSpan={3 + table.periods.length} className="bg-canvas/40 px-3 py-3">
                      <div className="sticky left-3 flex max-w-[calc(100vw-4rem)] items-start gap-2 xl:max-w-none">
                        <div className="min-w-0 flex-1 overflow-x-auto">
                          <RowChart
                            row={row}
                            ends={ends}
                            period={view.period}
                            baseLabel={baseLabel}
                          />
                        </div>
                        <button
                          type="button"
                          aria-label="Close chart"
                          onClick={() => onView({ row: undefined })}
                          className="grid size-6 place-items-center rounded-button text-tertiary hover:bg-hover hover:text-primary"
                        >
                          <X aria-hidden className="size-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function FinancialsTab({
  symbol,
  isFund,
  view,
  onView,
}: {
  symbol: string;
  isFund: boolean;
  view: FinancialsView;
  onView: (patch: Partial<FinancialsView>) => void;
}) {
  const navigate = useNavigate();
  const query = useFundamentals(symbol, view.statement, view.period, view.basis, PERIOD_COUNT);
  const providers = useProviders();
  const metrics = useMetrics();
  const table = query.data?.data;
  const meta = query.data?.meta;
  const missing = meta?.missing_capabilities ?? [];
  const providerId = meta?.provider ?? undefined;
  const providerName = providerId
    ? (providers.data?.find((p) => p.id === providerId)?.display_name ?? providerId)
    : undefined;
  const restated = useMemo(
    () => table?.rows.some((r) => r.values.some((c) => c?.restated)) ?? false,
    [table],
  );
  const derived = useMemo(
    () =>
      view.period !== "ttm" && (table?.rows.some((r) => r.values.some((c) => c?.derived)) ?? false),
    [table, view.period],
  );
  const hasRows = (table?.rows.length ?? 0) > 0;
  const units = view.common
    ? view.statement === "balance"
      ? "% of total assets"
      : "% of revenue"
    : "USD";
  const common = metrics.data?.common_size;

  return (
    <section
      aria-label={`${symbol} financial statements`}
      className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Statement"
          options={STATEMENTS}
          value={view.statement}
          onChange={(statement) => onView({ statement, row: undefined })}
        />
        <Segmented
          label="Period"
          options={PERIODS}
          value={view.period}
          onChange={(period) => onView({ period })}
        />
        <Toggle
          pressed={view.common}
          onChange={(c) => onView({ common: c })}
          hint={
            common
              ? `${common.description} ${common.formula}`
              : "Show each line as a share of revenue or total assets."
          }
        >
          Common size
        </Toggle>
        <Toggle
          pressed={view.basis === "original"}
          onChange={(on) => onView({ basis: on ? "original" : "latest" })}
          hint="Show every period as the company first reported it, before later restatements."
        >
          As first reported
        </Toggle>
        <div className={cn("ml-auto flex items-center gap-1", !hasRows && "hidden")}>
          <Download aria-hidden className="size-3.5 text-tertiary" />
          <span className="sr-only">Export</span>
          {(["csv", "xlsx"] as const).map((format) => (
            <a
              key={format}
              href={exportUrl(
                symbol,
                view.statement,
                view.period,
                view.basis,
                format,
                PERIOD_COUNT,
              )}
              download
              className="h-7 rounded-button px-2 text-dense leading-7 text-secondary hover:bg-hover hover:text-primary"
            >
              {format.toUpperCase()}
            </a>
          ))}
        </div>
      </div>

      {query.isPending ? (
        <div className="flex flex-col gap-1.5" aria-busy="true" aria-label="Loading statements">
          <Skeleton className="h-10 w-full" />
          {Array.from({ length: 12 }, (_, i) => (
            <Skeleton key={i} className="h-7 w-full" />
          ))}
        </div>
      ) : query.isError ? (
        <ErrorState
          title="Statements didn't load"
          detail="The request failed. Settings → Data health shows provider status."
          onRetry={() => void query.refetch()}
        />
      ) : !table || table.rows.length === 0 ? (
        missing.includes("fundamentals.facts_asreported") ? (
          <CapabilityGate
            missing
            capability="fundamentals.facts_asreported"
            reason="Financial statements come from SEC filings. SEC EDGAR is free and needs only a contact email."
            unlockedBy={[{ id: "sec_edgar", name: "SEC EDGAR", note: "free, email only" }]}
            onAddKey={(provider) =>
              void navigate({
                to: "/setup",
                search: { step: "keys", provider: provider ?? "sec_edgar" },
              })
            }
          />
        ) : (
          <EmptyState
            title={isFund ? "Funds don't file company statements" : "No statements for this period"}
            description={
              isFund
                ? "ETFs report holdings, not income statements or balance sheets."
                : "Nothing has been filed for this view yet. Try Annual, or another statement."
            }
          />
        )
      ) : (
        <Table table={table} view={view} onView={onView} units={units} />
      )}

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
        {meta?.fetched_at && (
          <FreshnessBadge
            freshness={
              providerId === "demo"
                ? { kind: "demo" }
                : { kind: "asof", at: new Date(meta.fetched_at) }
            }
            {...(providerId
              ? { provider: { id: providerId, name: providerName ?? providerId } }
              : {})}
          />
        )}
        <span>{view.common ? units : "USD; per-share in dollars"}</span>
        {restated && (
          <span>
            <sup className="text-warn">R</sup> restated in a later filing
          </span>
        )}
        {derived && (
          <span>
            <i>Italic</i>: derived (e.g. Q4 = year minus three quarters)
          </span>
        )}
        {view.period === "ttm" && hasRows && <span>TTM: each column sums four quarters</span>}
        {hasRows && <span className="ml-auto hidden md:inline">Click a row for its chart</span>}
      </div>
    </section>
  );
}
