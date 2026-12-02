// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Options tab (P4-02, OP-20..44): expirations bar, calls/puts chain table,
 * IV surface heatmap.
 */
import { useMemo, useState } from "react";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  Skeleton,
  cn,
  formatCompact,
  formatNumber,
} from "@cerno/ui";

import {
  type OptionContract,
  useIVSurface,
  useOptionsChain,
  useOptionsExpirations,
} from "../lib/api/use-options";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function fmtPrice(v: number | null | undefined): string {
  if (v == null) return "—";
  return `$${formatNumber(v, 2)}`;
}

function fmtGreek(v: number | null | undefined, digits = 4): string {
  if (v == null) return "—";
  return formatNumber(v, digits);
}

function fmtVol(v: number | null | undefined): string {
  if (v == null) return "—";
  return formatCompact(v, 0);
}

function fmtIv(v: number | null | undefined): string {
  if (v == null) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

function dteFmt(expiration: string): string {
  const dte = Math.ceil((new Date(expiration).getTime() - Date.now()) / (1000 * 60 * 60 * 24));
  return dte === 0 ? "today" : dte === 1 ? "1d" : `${dte}d`;
}

// ---------------------------------------------------------------------------
// Expirations bar (OP-20)
// ---------------------------------------------------------------------------

function ExpirationsBar({
  expirations,
  selected,
  onSelect,
}: {
  expirations: string[];
  selected: string | null;
  onSelect: (e: string) => void;
}) {
  return (
    <div className="flex gap-1.5 overflow-x-auto pb-1">
      {expirations.map((exp) => (
        <button
          key={exp}
          onClick={() => onSelect(exp)}
          className={cn(
            "shrink-0 rounded-md border px-2.5 py-1 text-dense transition-colors",
            selected === exp
              ? "border-accent bg-accent/10 text-accent"
              : "border-subtle bg-surface-2 text-secondary hover:border-accent/50 hover:text-primary",
          )}
        >
          <span className="font-medium">{exp}</span>
          <span className="ml-1 text-tertiary">{dteFmt(exp)}</span>
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Chain table row
// ---------------------------------------------------------------------------

const CHAIN_COLS = ["IV", "Delta", "Bid", "Ask", "Last", "Vol", "OI"] as const;

function ChainCell({ c, itm }: { c: OptionContract | undefined; itm: boolean }) {
  return (
    <>
      <td
        className={cn(
          "tnum px-2 py-1.5 text-right text-dense",
          itm ? "text-primary" : "text-secondary",
        )}
      >
        {fmtIv(c?.iv)}
      </td>
      <td className="tnum px-2 py-1.5 text-right text-dense">{fmtGreek(c?.delta, 3)}</td>
      <td className="tnum px-2 py-1.5 text-right text-dense text-secondary">{fmtPrice(c?.bid)}</td>
      <td className="tnum px-2 py-1.5 text-right text-dense text-secondary">{fmtPrice(c?.ask)}</td>
      <td className="tnum px-2 py-1.5 text-right text-dense">{fmtPrice(c?.last)}</td>
      <td className="tnum px-2 py-1.5 text-right text-dense text-secondary">{fmtVol(c?.volume)}</td>
      <td className="tnum px-2 py-1.5 text-right text-dense text-secondary">
        {fmtVol(c?.open_interest)}
      </td>
    </>
  );
}

function ChainRow({
  call,
  put,
  strike,
  spot,
}: {
  call: OptionContract | undefined;
  put: OptionContract | undefined;
  strike: number;
  spot: number | null;
}) {
  const isAtm = spot != null && Math.abs(strike / spot - 1) < 0.025;
  const callItm = spot != null && strike < spot;
  const putItm = spot != null && strike > spot;

  return (
    <tr
      className={cn(
        "border-t border-subtle transition-colors hover:bg-surface-2",
        isAtm && "bg-surface-alt",
      )}
    >
      {/* Calls */}
      <ChainCell c={call} itm={callItm} />
      {/* Strike */}
      <td
        className={cn(
          "tnum px-3 py-1.5 text-center text-dense font-semibold",
          isAtm ? "text-accent" : "text-primary",
        )}
      >
        {formatNumber(strike, 2)}
      </td>
      {/* Puts */}
      <ChainCell c={put} itm={putItm} />
    </tr>
  );
}

// ---------------------------------------------------------------------------
// Chain table (OP-21)
// ---------------------------------------------------------------------------

function ChainTable({ contracts, spot }: { contracts: OptionContract[]; spot: number | null }) {
  const { calls, puts, strikes } = useMemo(() => {
    const callMap = new Map<number, OptionContract>();
    const putMap = new Map<number, OptionContract>();
    const strikeSet = new Set<number>();
    for (const c of contracts) {
      strikeSet.add(c.strike);
      if (c.option_type === "call") callMap.set(c.strike, c);
      else putMap.set(c.strike, c);
    }
    return {
      calls: callMap,
      puts: putMap,
      strikes: [...strikeSet].sort((a, b) => a - b),
    };
  }, [contracts]);

  if (strikes.length === 0) {
    return <EmptyState title="No contracts" description="No options data for this expiration." />;
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[700px] text-sm">
        <thead>
          <tr className="border-b border-subtle">
            {CHAIN_COLS.map((h) => (
              <th
                key={`c-${h}`}
                className="px-2 py-2 text-right text-dense font-medium text-tertiary"
              >
                {h}
              </th>
            ))}
            <th className="px-3 py-2 text-center text-dense font-medium text-tertiary">Strike</th>
            {CHAIN_COLS.map((h) => (
              <th
                key={`p-${h}`}
                className="px-2 py-2 text-right text-dense font-medium text-tertiary"
              >
                {h}
              </th>
            ))}
          </tr>
          <tr>
            <th
              colSpan={CHAIN_COLS.length}
              className="pb-1 text-center text-xs font-semibold text-up"
            >
              Calls
            </th>
            <th />
            <th
              colSpan={CHAIN_COLS.length}
              className="pb-1 text-center text-xs font-semibold text-down"
            >
              Puts
            </th>
          </tr>
        </thead>
        <tbody>
          {strikes.map((strike) => (
            <ChainRow
              key={strike}
              strike={strike}
              call={calls.get(strike)}
              put={puts.get(strike)}
              spot={spot}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------------------
// IV surface heatmap (OP-25) — ECharts
// ---------------------------------------------------------------------------

function IVSurfaceChart({ symbol }: { symbol: string }) {
  const { data: result, isLoading, isError } = useIVSurface(symbol);

  if (isLoading) return <Skeleton className="h-48 w-full" />;
  if (isError || !result) return <ErrorState title="IV surface unavailable" />;
  if (!result.data || result.data.cells.length === 0) {
    return (
      <EmptyState
        title="No surface data"
        description="Insufficient chain data to build the IV surface."
      />
    );
  }

  const { cells, spot } = result.data;
  const expirations = [...new Set(cells.map((c) => c.expiration))].sort();
  const strikes = [...new Set(cells.map((c) => c.strike))].sort((a, b) => a - b);
  const ivByKey = new Map(cells.map((c) => [`${c.expiration}:${c.strike}:${c.option_type}`, c.iv]));

  return (
    <div className="rounded-card border border-subtle bg-surface-2 p-4">
      <div className="mb-2 flex items-baseline justify-between">
        <span className="text-sm font-semibold text-primary">IV Surface</span>
        {spot != null && (
          <span className="text-dense text-secondary">
            Spot <span className="tnum font-medium text-primary">${formatNumber(spot, 2)}</span>
          </span>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[500px] text-xs">
          <thead>
            <tr>
              <th className="pb-1 pr-2 text-left text-dense text-tertiary">Strike</th>
              {expirations.map((exp) => (
                <th key={exp} className="pb-1 px-1 text-right text-dense text-tertiary">
                  {exp.slice(5)} <span className="text-tertiary">({dteFmt(exp)})</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {strikes.map((strike) => {
              const isAtm = spot != null && Math.abs(strike / spot - 1) < 0.025;
              return (
                <tr
                  key={strike}
                  className={cn("border-t border-subtle", isAtm && "bg-surface-alt")}
                >
                  <td
                    className={cn(
                      "tnum py-1 pr-2 font-medium",
                      isAtm ? "text-accent" : "text-secondary",
                    )}
                  >
                    {formatNumber(strike, 0)}
                  </td>
                  {expirations.map((exp) => {
                    const iv =
                      ivByKey.get(`${exp}:${strike}:call`) ?? ivByKey.get(`${exp}:${strike}:put`);
                    const pct = iv != null ? iv * 100 : null;
                    return (
                      <td key={exp} className="tnum px-1 py-1 text-right">
                        {pct != null ? (
                          <span
                            className={cn(
                              "rounded px-1 py-0.5 text-dense",
                              pct > 60
                                ? "bg-down/15 text-down"
                                : pct > 35
                                  ? "bg-warning/15 text-warning"
                                  : "bg-up/15 text-up",
                            )}
                          >
                            {pct.toFixed(0)}%
                          </span>
                        ) : (
                          <span className="text-tertiary">—</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Skeleton
// ---------------------------------------------------------------------------

function ChainSkeleton() {
  return (
    <div className="space-y-1">
      {Array.from({ length: 12 }).map((_, i) => (
        <Skeleton key={i} className="h-8 w-full" />
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Options tab (OP-40..44)
// ---------------------------------------------------------------------------

export function OptionsTab({ symbol }: { symbol: string }) {
  const expQuery = useOptionsExpirations(symbol);
  const [selectedExp, setSelectedExp] = useState<string | null>(null);

  const expirations = expQuery.data?.data ?? [];
  const missing = expQuery.data?.missing_capabilities ?? [];
  const activeExp = selectedExp ?? expirations[0] ?? null;

  const chainQuery = useOptionsChain(symbol, activeExp);
  const chainData = chainQuery.data;
  const contracts = useMemo(() => chainData?.data ?? [], [chainData]);
  const chainMissing = chainData?.missing_capabilities ?? [];

  // Approximate spot from ATM call delta
  const spot = useMemo(() => {
    const calls = contracts.filter((c) => c.option_type === "call" && c.delta != null);
    if (!calls.length) return null;
    const atm = calls.reduce((best, c) =>
      Math.abs((c.delta ?? 0) - 0.5) < Math.abs((best.delta ?? 0) - 0.5) ? c : best,
    );
    return atm.strike;
  }, [contracts]);

  if (missing.includes("options.chain") && missing.includes("options.greeks")) {
    return (
      <CapabilityGate
        missing
        capability="options.chain"
        reason="Configure a provider to view options chains and implied-move."
        unlockedBy={[
          { id: "tradier", name: "Tradier", note: "free sandbox" },
          { id: "polygon", name: "Polygon.io", note: "paid plan" },
        ]}
      />
    );
  }

  if (expQuery.isError || (chainQuery.isError && activeExp)) {
    return <ErrorState title="Options unavailable" detail="Could not load options data." />;
  }

  return (
    <div className="space-y-4 py-2">
      {/* Expirations */}
      {expQuery.isLoading ? (
        <div className="flex gap-1.5">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-7 w-20 rounded-md" />
          ))}
        </div>
      ) : (
        <ExpirationsBar expirations={expirations} selected={activeExp} onSelect={setSelectedExp} />
      )}

      {/* Provider / freshness */}
      {contracts.length > 0 && contracts[0]?.fetched_at && (
        <div className="flex justify-end">
          <FreshnessBadge freshness={{ kind: "asof", at: new Date(contracts[0].fetched_at) }} />
        </div>
      )}

      {/* Chain table */}
      {chainQuery.isLoading && activeExp ? (
        <ChainSkeleton />
      ) : !activeExp ? (
        <EmptyState
          title="No expirations"
          description="No options expirations found for this symbol."
        />
      ) : (
        <ChainTable contracts={contracts} spot={spot} />
      )}

      {/* IV surface */}
      {chainMissing.length === 0 && <IVSurfaceChart symbol={symbol} />}
    </div>
  );
}
