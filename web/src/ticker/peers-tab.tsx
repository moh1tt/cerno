// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Peers tab (EQ-90, EQ-91): comparable table with auto peer set (same industry ·
 * similar size), user-editable additions/removals, heat-colored percentile cells,
 * and configurable columns. Peer preferences are stored per-symbol in this browser.
 */
import { useNavigate } from "@tanstack/react-router";
import { ChevronDown, PlusCircle, Settings2, X } from "lucide-react";
import { useRef, useState } from "react";
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  Skeleton,
  Tooltip,
  cn,
  formatCompact,
  formatNumber,
} from "@cerno/ui";

import { type PeerRow, usePeers } from "../lib/api/use-peers";
import { useMetrics } from "../lib/api/use-security";

// ---- Peer preferences -------------------------------------------------------------------

interface PeerPrefs {
  bySymbol: Record<string, { extra: string[]; exclude: string[] }>;
  setExtra: (symbol: string, tickers: string[]) => void;
  addExclude: (symbol: string, ticker: string) => void;
  removeExclude: (symbol: string, ticker: string) => void;
  reset: (symbol: string) => void;
}

export const usePeerPrefs = create<PeerPrefs>()(
  persist(
    (set) => ({
      bySymbol: {},
      setExtra: (symbol, tickers) =>
        set((s) => ({
          bySymbol: {
            ...s.bySymbol,
            [symbol]: { ...(s.bySymbol[symbol] ?? { extra: [], exclude: [] }), extra: tickers },
          },
        })),
      addExclude: (symbol, ticker) =>
        set((s) => {
          const cur = s.bySymbol[symbol] ?? { extra: [], exclude: [] };
          return {
            bySymbol: {
              ...s.bySymbol,
              [symbol]: { ...cur, exclude: [...new Set([...cur.exclude, ticker])] },
            },
          };
        }),
      removeExclude: (symbol, ticker) =>
        set((s) => {
          const cur = s.bySymbol[symbol] ?? { extra: [], exclude: [] };
          return {
            bySymbol: {
              ...s.bySymbol,
              [symbol]: { ...cur, exclude: cur.exclude.filter((t) => t !== ticker) },
            },
          };
        }),
      reset: (symbol) =>
        set((s) => ({
          bySymbol: Object.fromEntries(Object.entries(s.bySymbol).filter(([k]) => k !== symbol)),
        })),
    }),
    {
      name: "cerno.peers",
      storage: createJSONStorage(() => localStorage),
      partialize: ({ bySymbol }) => ({ bySymbol }),
    },
  ),
);

// ---- Column config ----------------------------------------------------------------------

type ColId = "market_cap" | "pe_ttm" | "ps_ttm" | "ev_ebitda" | "div_yield" | "beta";

interface ColDef {
  id: ColId;
  label: string;
  metric: string;
  format: (v: number | null | undefined) => string;
}

const times = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber(v, 1)}×`);
const pct = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber(v * 100, 2)}%`);
const usd = (v: number | null | undefined) =>
  v == null ? "—" : `$${formatCompact(Math.abs(v), 1)}`;

const COLS: readonly ColDef[] = [
  { id: "market_cap", label: "Mkt Cap", metric: "market_cap", format: usd },
  { id: "pe_ttm", label: "P/E", metric: "pe_ttm", format: times },
  { id: "ps_ttm", label: "P/S", metric: "ps_ttm", format: times },
  { id: "ev_ebitda", label: "EV/EBITDA", metric: "ev_ebitda", format: times },
  { id: "div_yield", label: "Div Yield", metric: "dividend_yield_ttm", format: pct },
  {
    id: "beta",
    label: "Beta",
    metric: "beta_2y",
    format: (v) => (v == null ? "—" : formatNumber(v, 2)),
  },
] as const;

const DEFAULT_COLS: Set<ColId> = new Set([
  "market_cap",
  "pe_ttm",
  "ps_ttm",
  "ev_ebitda",
  "div_yield",
  "beta",
]);

// ---- Heat cell --------------------------------------------------------------------------

/** Accent tint at 0–20% opacity based on percentile; transparent at 50th, max at extremes. */
function heatStyle(pct: number | null | undefined): React.CSSProperties {
  if (pct == null) return {};
  const intensity = Math.abs(pct - 0.5) * 2; // 0 at median, 1 at extremes
  return {
    backgroundColor: `color-mix(in oklch, var(--color-accent) ${Math.round(intensity * 18)}%, transparent)`,
  };
}

// ---- Table row --------------------------------------------------------------------------

function PeerRowEl({
  row,
  cols,
  onExclude,
}: {
  row: PeerRow;
  cols: Set<ColId>;
  onExclude?: (ticker: string) => void;
}) {
  const metrics = useMetrics();
  return (
    <tr
      className={cn(
        "group h-row border-b border-subtle",
        row.is_subject ? "bg-hover font-medium" : "text-primary hover:bg-hover/50",
      )}
    >
      <td className="whitespace-nowrap py-1 pr-3 font-mono text-dense text-primary">
        {row.symbol}
        {row.is_extra && (
          <span className="ml-1.5 rounded-chip bg-hover px-1 text-micro text-tertiary">+</span>
        )}
      </td>
      <td className="max-w-48 py-1 pr-3">
        <span className="block truncate text-dense text-secondary">{row.name}</span>
      </td>
      {COLS.filter((c) => cols.has(c.id)).map((col) => {
        const val = row[col.id];
        const percentile = row.pct[col.id as keyof typeof row.pct];
        const def = metrics.data?.[col.metric];
        return (
          <td
            key={col.id}
            className="py-1 pr-3 text-right whitespace-nowrap text-dense tnum"
            style={heatStyle(percentile)}
          >
            <Tooltip content={def ? `${def.description} ${def.formula}` : col.label}>
              <span className="underline decoration-transparent underline-offset-4 hover:decoration-subtle hover:decoration-dotted">
                {col.format(val)}
              </span>
            </Tooltip>
          </td>
        );
      })}
      <td className="py-1 pl-1 text-right">
        {!row.is_subject && onExclude && (
          <button
            type="button"
            onClick={() => onExclude(row.symbol)}
            aria-label={`Remove ${row.symbol} from peers`}
            className="invisible rounded px-1 text-tertiary hover:text-primary group-hover:visible"
          >
            <X aria-hidden className="size-3.5" />
          </button>
        )}
      </td>
    </tr>
  );
}

// ---- Add peer input ---------------------------------------------------------------------

function AddPeerInput({ onAdd }: { onAdd: (ticker: string) => void }) {
  const [val, setVal] = useState("");
  const submit = () => {
    const t = val.trim().toUpperCase();
    if (t) {
      onAdd(t);
      setVal("");
    }
  };
  return (
    <div className="flex items-center gap-2">
      <input
        type="text"
        value={val}
        onChange={(e) => setVal(e.target.value.toUpperCase())}
        onKeyDown={(e) => e.key === "Enter" && submit()}
        placeholder="Add ticker…"
        className="h-7 w-28 rounded-button border border-subtle bg-surface px-2 font-mono text-dense text-primary placeholder:text-tertiary focus:border-accent focus:outline-none"
        maxLength={10}
        spellCheck={false}
      />
      <button
        type="button"
        onClick={submit}
        disabled={!val.trim()}
        aria-label="Add peer"
        className="inline-flex h-7 items-center gap-1 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary disabled:opacity-40 disabled:hover:bg-transparent"
      >
        <PlusCircle aria-hidden className="size-3.5" />
        Add
      </button>
    </div>
  );
}

// ---- Column chooser dropdown ------------------------------------------------------------

function ColChooser({
  cols,
  onChange,
}: {
  cols: Set<ColId>;
  onChange: (cols: Set<ColId>) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Configure columns"
        className="inline-flex h-7 items-center gap-1 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary"
      >
        <Settings2 aria-hidden className="size-3.5" />
        Columns
        <ChevronDown aria-hidden className="size-3" />
      </button>
      {open && (
        <div className="absolute right-0 top-full z-10 mt-1 w-44 rounded-card border border-subtle bg-surface p-2 shadow-lg">
          {COLS.map((col) => (
            <label
              key={col.id}
              className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-dense hover:bg-hover"
            >
              <input
                type="checkbox"
                checked={cols.has(col.id)}
                onChange={(e) => {
                  const next = new Set(cols);
                  if (e.target.checked) next.add(col.id);
                  else next.delete(col.id);
                  onChange(next);
                }}
                className="accent-accent"
              />
              <span>{col.label}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

// ---- Main tab component -----------------------------------------------------------------

export function PeersTab({ symbol, isFund }: { symbol: string; isFund: boolean }) {
  const navigate = useNavigate();
  const prefs = usePeerPrefs((s) => s.bySymbol[symbol] ?? { extra: [], exclude: [] });
  const setExtra = usePeerPrefs((s) => s.setExtra);
  const addExclude = usePeerPrefs((s) => s.addExclude);
  const removeExclude = usePeerPrefs((s) => s.removeExclude);
  const reset = usePeerPrefs((s) => s.reset);

  const query = usePeers(symbol, prefs.extra, prefs.exclude);
  const [cols, setCols] = useState<Set<ColId>>(DEFAULT_COLS);
  const [showAdd, setShowAdd] = useState(false);

  if (isFund)
    return (
      <EmptyState
        title="Peer comparison isn't available for ETFs"
        description="ETFs hold baskets of securities; there's no single-company multiple to compare."
      />
    );

  if (query.isPending)
    return (
      <div
        className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
        aria-busy="true"
        aria-label="Loading peers"
      >
        <Skeleton className="h-5 w-64" />
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="h-row w-full" />
        ))}
      </div>
    );

  if (query.isError || !query.data)
    return (
      <ErrorState
        title="Peers didn't load"
        detail="The request failed. Settings → Data health shows provider status."
        onRetry={() => void query.refetch()}
      />
    );

  const { data: envelope } = query;
  const { data, meta } = envelope;
  const missing = meta?.missing_capabilities ?? [];

  const hasPeers = data.peers.length > 1;
  const isEdited = prefs.extra.length > 0 || prefs.exclude.length > 0;

  const handleAdd = (ticker: string) => {
    if (ticker === symbol.toUpperCase()) return;
    setExtra(symbol, [...new Set([...prefs.extra, ticker])]);
  };

  const handleExclude = (ticker: string) => {
    // If it was a user-added extra, remove it; otherwise add to exclude list
    if (prefs.extra.includes(ticker)) {
      setExtra(
        symbol,
        prefs.extra.filter((t) => t !== ticker),
      );
    } else {
      addExclude(symbol, ticker);
    }
  };

  if (!hasPeers && missing.includes("bars.daily"))
    return (
      <CapabilityGate
        missing
        capability="bars.daily"
        reason="Price data is needed to find peers by size and compute multiples."
        unlockedBy={[
          { id: "tiingo", name: "Tiingo", note: "free key" },
          { id: "finnhub", name: "Finnhub", note: "free key" },
        ]}
        onAddKey={(p) =>
          void navigate({ to: "/setup", search: { step: "keys", provider: p ?? "tiingo" } })
        }
      />
    );

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-label="Comparable companies"
        className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
      >
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div>
            <h2 className="text-body font-semibold text-primary">Comparable companies</h2>
            {data.industry && (
              <p className="text-micro text-tertiary">
                {[data.sector, data.industry].filter(Boolean).join(" · ")}
                {data.auto_count > 0 && ` · ${data.auto_count} similar-size peers`}
              </p>
            )}
            {!data.industry && (
              <p className="text-micro text-tertiary">
                Industry not classified — only user-added peers shown.
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            {isEdited && (
              <button
                type="button"
                onClick={() => reset(symbol)}
                className="text-micro text-tertiary hover:text-primary"
              >
                Reset
              </button>
            )}
            <button
              type="button"
              onClick={() => setShowAdd((v) => !v)}
              className="inline-flex h-7 items-center gap-1 rounded-button px-2 text-dense text-secondary hover:bg-hover hover:text-primary"
            >
              <PlusCircle aria-hidden className="size-3.5" />
              Add
            </button>
            <ColChooser cols={cols} onChange={setCols} />
          </div>
        </div>

        {showAdd && (
          <div className="flex flex-wrap items-center gap-3 rounded-card border border-subtle bg-hover/40 px-3 py-2">
            <span className="text-dense text-secondary">Add a peer:</span>
            <AddPeerInput
              onAdd={(t) => {
                handleAdd(t);
                setShowAdd(false);
              }}
            />
          </div>
        )}

        {/* Excluded tickers badge list */}
        {prefs.exclude.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-micro text-tertiary">Excluded:</span>
            {prefs.exclude.map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => removeExclude(symbol, t)}
                className="inline-flex items-center gap-1 rounded-chip bg-hover px-1.5 text-micro text-secondary hover:text-primary"
              >
                {t}
                <X aria-hidden className="size-2.5" />
              </button>
            ))}
          </div>
        )}

        {/* Table */}
        {!hasPeers ? (
          <EmptyState
            title="No comparable companies found"
            description="No other classified, priced companies share this industry and size. Add peers manually with the + Add button."
          />
        ) : (
          <div className="-mx-4 overflow-x-auto px-4">
            <table className="w-full min-w-[32rem] border-collapse">
              <caption className="sr-only">
                Comparable companies for {symbol}, sorted by size proximity
              </caption>
              <thead>
                <tr className="h-row border-b border-subtle text-left text-micro text-tertiary">
                  <th scope="col" className="pr-3 font-normal">
                    Symbol
                  </th>
                  <th scope="col" className="pr-3 font-normal">
                    Name
                  </th>
                  {COLS.filter((c) => cols.has(c.id)).map((col) => (
                    <th key={col.id} scope="col" className="pr-3 text-right font-normal">
                      {col.label}
                    </th>
                  ))}
                  <th scope="col" className="pl-1 font-normal" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {data.peers.map((row) => (
                  <PeerRowEl key={row.symbol} row={row} cols={cols} onExclude={handleExclude} />
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Footnote */}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
          {meta?.fetched_at && (
            <FreshnessBadge freshness={{ kind: "asof", at: new Date(meta.fetched_at) }} />
          )}
          <span>Multiples use trailing-twelve-month figures. Research only, not advice.</span>
        </div>
      </section>
    </div>
  );
}
