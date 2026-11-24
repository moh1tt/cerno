// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Ownership tab: insider transactions (EQ-71) with 12 months of net open-market buying and
 * cluster-buy flags (methodology: ≥ 3 insiders in 30 days). Institutional holders (EQ-70)
 * arrive with the opt-in SEC 13F download; until then that section shows its gate.
 */
import { useNavigate } from "@tanstack/react-router";
import { Users } from "lucide-react";
import { useMemo, useState } from "react";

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

import { type InsiderMonth, type InsiderTrade, useInsiders } from "../lib/api/use-ownership";
import { useProviders } from "../lib/api/use-providers";
import { useMetrics } from "../lib/api/use-security";
import { Toggle } from "./controls";

const DAY = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});
const MONTH = new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" });
const day = (iso: string) => DAY.format(new Date(`${iso}T00:00:00Z`));
const usd = (v: number) => `$${formatCompact(Math.abs(v), 1)}`;
const signedUsd = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${usd(v)}`;

export function OwnershipTab({ symbol, isFund }: { symbol: string; isFund: boolean }) {
  const query = useInsiders(symbol);
  const navigate = useNavigate();
  const providers = useProviders();
  const meta = query.data?.meta;
  const missing = meta?.missing_capabilities ?? [];
  const data = query.data?.data;
  const providerId = meta?.provider ?? undefined;
  const providerName = providerId
    ? (providers.data?.find((p) => p.id === providerId)?.display_name ?? providerId)
    : undefined;
  const onAddKey = (provider?: string) =>
    void navigate({ to: "/setup", search: { step: "keys", provider: provider ?? "sec_edgar" } });

  if (isFund)
    return (
      <EmptyState
        icon={Users}
        title="Funds don't have insiders"
        description="Form 4 insider trades and 13F holders are reported for companies, not ETFs."
      />
    );

  return (
    <div className="flex flex-col gap-4">
      <section
        aria-label="Insider transactions"
        className="flex min-w-0 flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
      >
        <h2 className="text-section font-semibold text-primary">Insider transactions</h2>
        {query.isPending ? (
          <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading insiders">
            <Skeleton className="h-12 w-72" />
            <Skeleton className="h-40 w-full" />
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-row w-full" />
            ))}
          </div>
        ) : query.isError || !data ? (
          <ErrorState
            title="Insider trades didn't load"
            detail="The request failed. Settings → Data health shows provider status."
            onRetry={() => void query.refetch()}
          />
        ) : data.transactions.length === 0 && missing.includes("ownership.insiders") ? (
          <CapabilityGate
            missing
            capability="ownership.insiders"
            reason="Insider trades come from SEC Form 4 filings. SEC EDGAR is free and needs only a contact email; Finnhub's free key works too."
            unlockedBy={[
              { id: "sec_edgar", name: "SEC EDGAR", note: "free, email only" },
              { id: "finnhub", name: "Finnhub", note: "free key" },
            ]}
            onAddKey={onAddKey}
          />
        ) : data.transactions.length === 0 ? (
          <EmptyState
            title="No insider trades reported"
            description="No Form 4 filings were found for this company recently."
          />
        ) : (
          <Insiders data={data} />
        )}
        {meta?.fetched_at && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
            <FreshnessBadge
              freshness={{ kind: "asof", at: new Date(meta.fetched_at) }}
              {...(providerId
                ? { provider: { id: providerId, name: providerName ?? providerId } }
                : {})}
            />
            {data?.covered_from && (
              <span>Covers trades since {day(data.covered_from)}, from the latest Form 4s.</span>
            )}
          </div>
        )}
      </section>

      <section
        aria-label="Institutional holders"
        className="flex flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
      >
        <h2 className="text-section font-semibold text-primary">Institutional holders</h2>
        <CapabilityGate
          missing={missing.includes("ownership.institutions")}
          capability="ownership.institutions"
          reason="Top holders and their quarter-on-quarter changes come from SEC 13F reports. They arrive with an optional download of SEC's quarterly 13F data, coming in the next release."
        />
      </section>
    </div>
  );
}

function Insiders({ data }: { data: NonNullable<ReturnType<typeof useInsiders>["data"]>["data"] }) {
  const metrics = useMetrics();
  const [signalOnly, setSignalOnly] = useState(false);
  const rows = signalOnly ? data.transactions.filter((t) => t.side !== "other") : data.transactions;
  const net = data.net_value_12m;
  const latest = data.clusters.at(-1);
  const netDef = metrics.data?.insider_net_value;
  const clusterDef = metrics.data?.insider_cluster_buy;
  return (
    <>
      <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <div className="flex flex-col">
          <Tooltip content={netDef ? `${netDef.description} ${netDef.formula}` : "Net buying"}>
            <span className="text-dense text-secondary underline decoration-subtle decoration-dotted underline-offset-4">
              Net open-market buying, 12 months
            </span>
          </Tooltip>
          <span className="text-panel font-semibold text-primary tnum">
            <span
              aria-hidden
              className={cn("mr-1 text-section", net > 0 ? "text-up" : net < 0 && "text-down")}
            >
              {net > 0 ? "▲" : net < 0 ? "▼" : ""}
            </span>
            {signedUsd(net)}
            <span className="sr-only">{net > 0 ? " net bought" : net < 0 ? " net sold" : ""}</span>
          </span>
        </div>
        {latest && (
          <Tooltip
            content={clusterDef ? `${clusterDef.description} ${clusterDef.formula}` : "Cluster buy"}
          >
            <span
              role="status"
              className="rounded-chip bg-tint-up px-2 py-1 text-dense text-primary"
            >
              <span aria-hidden className="mr-1 font-semibold text-up">
                ●
              </span>
              Cluster buy: {latest.insiders.length} insiders, {day(latest.start)} –{" "}
              {day(latest.end)}
            </span>
          </Tooltip>
        )}
      </div>
      <MonthlyChart months={data.monthly} />
      <div className="flex flex-wrap items-center gap-2">
        <Toggle
          pressed={signalOnly}
          onChange={setSignalOnly}
          hint="Hide grants, option exercises, tax withholding and gifts: they aren't buying or selling decisions."
        >
          Buys and sales only
        </Toggle>
      </div>
      <div className="-mx-4 overflow-x-auto px-4">
        <table className="w-full min-w-[44rem] text-dense">
          <caption className="sr-only">Insider transactions, newest first</caption>
          <thead>
            <tr className="h-row border-b border-subtle text-left text-micro text-tertiary">
              <th scope="col" className="pr-3 font-normal">
                Date
              </th>
              <th scope="col" className="pr-3 font-normal">
                Insider
              </th>
              <th scope="col" className="pr-3 font-normal">
                Type
              </th>
              <th scope="col" className="pr-3 text-right font-normal">
                Shares
              </th>
              <th scope="col" className="pr-3 text-right font-normal">
                Price
              </th>
              <th scope="col" className="pr-3 text-right font-normal">
                Value
              </th>
              <th scope="col" className="text-right font-normal">
                Owned after
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t, i) => (
              <Row key={`${t.accession ?? ""}-${i}`} t={t} />
            ))}
          </tbody>
        </table>
        {rows.length === 0 && (
          <p className="py-4 text-dense text-tertiary">
            No open-market buys or sales in this period.
          </p>
        )}
      </div>
    </>
  );
}

function Row({ t }: { t: InsiderTrade }) {
  const muted = t.side === "other";
  return (
    <tr className={cn("h-row border-b border-subtle", muted ? "text-tertiary" : "text-primary")}>
      <td className="pr-3 whitespace-nowrap tnum">{day(t.transaction_date)}</td>
      <td className="max-w-56 py-1 pr-3">
        <span className="block truncate">{t.insider_name}</span>
        {t.title && <span className="block truncate text-micro text-tertiary">{t.title}</span>}
      </td>
      <td className="pr-3 whitespace-nowrap">
        {t.side !== "other" && (
          <span aria-hidden className={cn("mr-1", t.side === "buy" ? "text-up" : "text-down")}>
            {t.side === "buy" ? "▲" : "▼"}
          </span>
        )}
        {t.code_label}
      </td>
      <td className="pr-3 text-right whitespace-nowrap tnum">
        {t.shares > 0 ? "+" : t.shares < 0 ? "−" : ""}
        {formatNumber(Math.abs(t.shares), 0)}
      </td>
      <td className="pr-3 text-right whitespace-nowrap tnum">
        {t.price ? `$${formatNumber(t.price, 2)}` : "—"}
      </td>
      <td className="pr-3 text-right whitespace-nowrap tnum">{t.value ? usd(t.value) : "—"}</td>
      <td className="text-right whitespace-nowrap tnum">
        {t.shares_after != null ? formatNumber(t.shares_after, 0) : "—"}
      </td>
    </tr>
  );
}

const monthLabel = (iso: string) => MONTH.format(new Date(`${iso}T00:00:00Z`));

/** Bought above the axis, sold below; a table copy for screen readers. */
function MonthlyChart({ months }: { months: InsiderMonth[] }) {
  const max = useMemo(() => Math.max(1, ...months.flatMap((m) => [m.bought, m.sold])), [months]);
  const any = months.some((m) => m.bought || m.sold);
  const pct = (v: number) => Math.max(4, (v / max) * 100);
  return (
    <figure className="flex flex-col gap-1">
      <figcaption className="flex flex-wrap gap-x-4 text-micro text-tertiary">
        <span>Open-market value per month</span>
        <span>
          <span aria-hidden className="text-up">
            ▲
          </span>{" "}
          bought (above the line)
        </span>
        <span>
          <span aria-hidden className="text-down">
            ▼
          </span>{" "}
          sold (below)
        </span>
      </figcaption>
      {any ? (
        <div
          role="img"
          aria-label="Insider buying and selling by month, last 12 months"
          className="grid gap-x-1 sm:gap-x-2"
          style={{ gridTemplateColumns: `repeat(${months.length}, minmax(0, 1fr))` }}
        >
          {months.map((m) => {
            const label = monthLabel(m.month);
            return (
              <div key={m.month} className="flex flex-col items-center">
                <div className="flex h-16 w-full items-end justify-center border-b border-strong">
                  {m.bought > 0 && (
                    <div
                      title={`${label}: bought ${usd(m.bought)}`}
                      className="w-full max-w-7 rounded-t-chip bg-up"
                      style={{ height: `${pct(m.bought)}%` }}
                    />
                  )}
                </div>
                <div className="flex h-16 w-full items-start justify-center">
                  {m.sold > 0 && (
                    <div
                      title={`${label}: sold ${usd(m.sold)}`}
                      className="w-full max-w-7 rounded-b-chip bg-down"
                      style={{ height: `${pct(m.sold)}%` }}
                    />
                  )}
                </div>
                <span aria-hidden className="pt-1 text-micro text-tertiary">
                  {label}
                </span>
              </div>
            );
          })}
        </div>
      ) : (
        <p className="py-6 text-dense text-tertiary">
          No open-market buys or sales in the last 12 months; insiders only received or exercised
          shares.
        </p>
      )}
      <table className="sr-only">
        <caption>Insider open-market value by month</caption>
        <thead>
          <tr>
            <th scope="col">Month</th>
            <th scope="col">Bought</th>
            <th scope="col">Sold</th>
          </tr>
        </thead>
        <tbody>
          {months.map((m) => (
            <tr key={m.month}>
              <th scope="row">{MONTH.format(new Date(`${m.month}T00:00:00Z`))}</th>
              <td>{usd(m.bought)}</td>
              <td>{usd(m.sold)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
