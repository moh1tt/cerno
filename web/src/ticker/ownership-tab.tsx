// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Ownership tab: insider transactions (EQ-71) with 12 months of net open-market buying and
 * cluster-buy flags (methodology: ≥ 3 insiders in 30 days), and institutional holders from
 * SEC 13F data sets (EQ-70), loaded by the opt-in "13F institutional holders" job.
 */
import { useNavigate } from "@tanstack/react-router";
import { Building2, Users } from "lucide-react";
import { useMemo, useState } from "react";

import {
  Button,
  CapabilityGate,
  DeltaBadge,
  EmptyState,
  ErrorState,
  FreshnessBadge,
  Skeleton,
  Tooltip,
  cn,
  formatCompact,
  formatNumber,
} from "@cerno/ui";

import {
  type InsiderMonth,
  type InsiderTrade,
  type InstitutionalHolder,
  type Institutions as InstitutionsData,
  useInsiders,
  useInstitutions,
} from "../lib/api/use-ownership";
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

      <InstitutionsSection symbol={symbol} onAddKey={onAddKey} />
    </div>
  );
}

const quarter = (iso: string) => {
  const d = new Date(`${iso}T00:00:00Z`);
  return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${d.getUTCFullYear()}`;
};
const pct = (v: number | null | undefined) => (v == null ? "—" : `${formatNumber(v * 100, 1)}%`);

const GATE_REASON =
  "Top holders and their quarter-over-quarter changes come from SEC 13F reports. Cerno can " +
  "download SEC's quarterly 13F data (about 100 MB per quarter; two quarters are kept). It's " +
  "off by default: turn on the “13F institutional holders” job in Settings → Jobs. It needs " +
  "SEC EDGAR, which is free.";

function InstitutionsSection({
  symbol,
  onAddKey,
}: {
  symbol: string;
  onAddKey: (provider?: string) => void;
}) {
  const query = useInstitutions(symbol);
  const navigate = useNavigate();
  const meta = query.data?.meta;
  const data = query.data?.data;
  const gated = meta?.missing_capabilities?.includes("ownership.institutions") ?? false;
  return (
    <section
      aria-label="Institutional holders"
      className="flex min-w-0 flex-col gap-3 rounded-card border border-subtle bg-surface p-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="text-section font-semibold text-primary">Institutional holders</h2>
        {data?.period && (
          <span className="text-dense text-secondary">
            {quarter(data.period)} · quarter ended {day(data.period)}
          </span>
        )}
      </div>
      {query.isPending ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading holders">
          <Skeleton className="h-12 w-80" />
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-row w-full" />
          ))}
        </div>
      ) : query.isError || !data ? (
        <ErrorState
          title="Institutional holders didn't load"
          detail="The request failed. Settings → Data health shows the 13F data set."
          onRetry={() => void query.refetch()}
        />
      ) : gated ? (
        <div className="flex flex-col gap-3">
          <CapabilityGate
            missing
            capability="ownership.institutions"
            reason={GATE_REASON}
            unlockedBy={[{ id: "sec_edgar", name: "SEC EDGAR", note: "free, email only" }]}
            onAddKey={onAddKey}
          />
          <div className="flex justify-center">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void navigate({ to: "/settings/jobs" })}
            >
              Open Settings → Jobs
            </Button>
          </div>
        </div>
      ) : !data.period ? (
        <EmptyState
          icon={Building2}
          title={data.matched ? "No complete quarter yet" : "No 13F holders matched yet"}
          description={
            data.matched
              ? "A quarter is shown once its 45-day filing deadline has passed and its reports are loaded."
              : data.pending_cusips > 0
                ? `13F reports name securities by CUSIP. ${formatNumber(data.pending_cusips, 0)} CUSIPs are still waiting to be matched to tickers; the 13F job continues on its next run.`
                : "No 13F filer reported a position in this company in the loaded quarters."
          }
        />
      ) : (
        <InstitutionsBody data={data} />
      )}
      {meta?.fetched_at && !gated && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-micro text-tertiary">
          <FreshnessBadge
            freshness={{ kind: "asof", at: new Date(meta.fetched_at) }}
            provider={{ id: "sec_edgar", name: "SEC EDGAR" }}
          />
          <span>
            13F reports are filed up to 45 days after each quarter; holdings exclude options and
            bonds.
          </span>
        </div>
      )}
    </section>
  );
}

function InstitutionsBody({ data }: { data: InstitutionsData }) {
  const metrics = useMetrics();
  const ownDef = metrics.data?.inst_ownership;
  const changeDef = metrics.data?.inst_holder_change;
  const latest = data.trend.at(-1);
  const before = data.trend.at(-2);
  const delta =
    latest?.ownership != null && before?.ownership != null
      ? (latest.ownership - before.ownership) * 100
      : null;
  return (
    <>
      <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
        <div className="flex flex-col">
          <Tooltip
            content={ownDef ? `${ownDef.description} ${ownDef.formula}` : "Institutional ownership"}
          >
            <span className="text-dense text-secondary underline decoration-subtle decoration-dotted underline-offset-4">
              Institutional ownership
            </span>
          </Tooltip>
          <span className="flex items-baseline gap-2">
            <span className="text-panel font-semibold text-primary tnum">
              {pct(latest?.ownership)}
            </span>
            {delta != null && before && (
              <span className="text-dense">
                <DeltaBadge value={delta} digits={1} kind="absolute" />
                <span className="ml-1 text-tertiary">pts vs {quarter(before.period)}</span>
              </span>
            )}
          </span>
        </div>
        <div className="flex flex-col">
          <span className="text-dense text-secondary">13F holders</span>
          <span className="text-panel font-semibold text-primary tnum">
            {formatNumber(data.holder_count, 0)}
          </span>
        </div>
        {data.previous_period && (
          <div className="flex flex-col text-dense text-secondary">
            <span className="tnum">
              <span aria-hidden className="mr-1 text-up">
                ▲
              </span>
              {formatNumber(data.new_count, 0)} new position{data.new_count === 1 ? "" : "s"}
            </span>
            <span className="tnum">
              <span aria-hidden className="mr-1 text-down">
                ▼
              </span>
              {formatNumber(data.sold_out_count, 0)} sold out
            </span>
          </div>
        )}
        {data.trend.length > 1 && (
          <table className="text-dense">
            <caption className="text-left text-micro text-tertiary">Ownership by quarter</caption>
            <tbody>
              {data.trend.map((q) => (
                <tr key={q.period}>
                  <th scope="row" className="pr-3 text-left font-normal text-secondary">
                    {quarter(q.period)}
                  </th>
                  <td className="pr-3 text-right text-primary tnum">{pct(q.ownership)}</td>
                  <td className="text-right text-tertiary tnum">
                    {formatNumber(q.holders, 0)} holder{q.holders === 1 ? "" : "s"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="-mx-4 overflow-x-auto px-4">
        <table className="w-full min-w-[40rem] text-dense">
          <caption className="sr-only">
            Top {data.holders.length} institutional holders by shares
          </caption>
          <thead>
            <tr className="h-row border-b border-subtle text-left text-micro text-tertiary">
              <th scope="col" className="pr-3 font-normal">
                Manager
              </th>
              <th scope="col" className="pr-3 text-right font-normal">
                Shares
              </th>
              <th scope="col" className="pr-3 text-right font-normal">
                Value
              </th>
              <th scope="col" className="pr-3 text-right font-normal">
                <Tooltip
                  content={
                    changeDef ? `${changeDef.description} ${changeDef.formula}` : "Change in shares"
                  }
                >
                  <span className="underline decoration-subtle decoration-dotted underline-offset-4">
                    Change
                  </span>
                </Tooltip>
              </th>
              <th scope="col" className="text-right font-normal">
                Change %
              </th>
            </tr>
          </thead>
          <tbody>
            {data.holders.map((h) => (
              <HolderRow key={h.filer_cik} h={h} compare={data.previous_period != null} />
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function HolderRow({ h, compare }: { h: InstitutionalHolder; compare: boolean }) {
  return (
    <tr className="h-row border-b border-subtle text-primary">
      <td className="max-w-72 py-1 pr-3">
        <span className="block truncate">{h.filer_name}</span>
      </td>
      <td className="pr-3 text-right whitespace-nowrap tnum">{formatNumber(h.shares, 0)}</td>
      <td className="pr-3 text-right whitespace-nowrap tnum">{usd(h.value_usd)}</td>
      <td className="pr-3 text-right whitespace-nowrap tnum">
        {compare && h.status !== "unreported" ? (
          <DeltaBadge value={h.change} digits={0} kind="absolute" />
        ) : (
          "—"
        )}
      </td>
      <td className="text-right whitespace-nowrap tnum">
        {!compare ? (
          "—"
        ) : h.status === "unreported" ? (
          <span
            className="text-secondary"
            title="This manager's previous 13F report listed no share positions, so the change is unknown."
          >
            No prior report
          </span>
        ) : h.status === "new" ? (
          <span className="rounded-chip bg-tint-up px-1.5 text-micro text-primary">New</span>
        ) : (
          <DeltaBadge value={(h.change_pct ?? 0) * 100} digits={1} kind="percent" />
        )}
      </td>
    </tr>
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
