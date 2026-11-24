// SPDX-License-Identifier: AGPL-3.0-or-later
import { useNavigate } from "@tanstack/react-router";
import { ExternalLink, TriangleAlert } from "lucide-react";
import { useEffect, useRef } from "react";

import {
  CapabilityGate,
  EmptyState,
  ErrorState,
  type Freshness,
  FreshnessBadge,
  type GateProvider,
  Monogram,
  PriceTicker,
  Skeleton,
  SkeletonText,
  StatGrid,
  type StatItem,
  cn,
  formatCompact,
} from "@cerno/ui";

import {
  type Security,
  UnknownSymbolError,
  useMetrics,
  useSecurity,
} from "../lib/api/use-security";
import { useQuote } from "../lib/live/quotes";
import { useRecents } from "../shell/recents";
import { formatStat } from "./format";
import { TABS, type TabId } from "./tabs";
import { PriceChart } from "./price-chart";

const NEWS: readonly GateProvider[] = [
  { id: "finnhub", name: "Finnhub", note: "free key" },
  { id: "marketaux", name: "Marketaux", note: "free key" },
];

function quoteFreshness(mode: string | undefined, ts: string | undefined): Freshness {
  switch (mode) {
    case "live":
      return { kind: "realtime" };
    case "delayed":
      return { kind: "delayed", minutes: 15 };
    case "demo":
      return { kind: "demo" };
    default:
      return ts ? { kind: "asof", at: new Date(ts) } : { kind: "eod" };
  }
}

function Header({ security }: { security: Security }) {
  const { quote } = useQuote(security.symbol);
  const price = quote?.last ?? security.key_stats.price ?? null;
  return (
    <header className="flex flex-wrap items-end gap-x-6 gap-y-3">
      <div className="flex min-w-0 items-center gap-3">
        <Monogram id={security.symbol} label={security.name} size="md" />
        <div className="min-w-0">
          <h1 className="flex items-baseline gap-2">
            <span className="font-mono text-section font-semibold text-primary">
              {security.symbol}
            </span>
            <span className="truncate text-body text-secondary">{security.name}</span>
          </h1>
          <p className="text-dense text-tertiary">
            {[security.exchange, security.type === "etf" ? "ETF" : security.sector]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
      </div>
      <div className="flex items-end gap-3">
        <PriceTicker
          size="hero"
          price={price}
          change={quote?.change ?? null}
          changePercent={quote?.change_pct ?? null}
        />
        {quote && (
          <FreshnessBadge
            freshness={quoteFreshness(quote.mode, quote.ts)}
            provider={{ id: quote.provider, name: quote.badge }}
            fetchedAt={new Date(quote.ts)}
            className="mb-1.5"
          />
        )}
      </div>
    </header>
  );
}

function KeyStats({ security }: { security: Security }) {
  const metrics = useMetrics();
  const items: StatItem[] = security.key_stats.stats.map((s) => {
    const def = metrics.data?.[s.id];
    return {
      label: def?.label ?? s.id,
      value: formatStat(s.value, def?.unit ?? "number"),
      ...(def
        ? {
            definition: (
              <span className="flex max-w-72 flex-col gap-1">
                <span>{def.description}</span>
                <span className="font-mono text-micro text-tertiary">{def.formula}</span>
              </span>
            ),
          }
        : {}),
    };
  });
  const asOf = security.key_stats.as_of;
  return (
    <section
      aria-labelledby="key-stats"
      className="rounded-card border border-subtle bg-surface p-4"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 id="key-stats" className="text-body font-semibold text-primary">
          Key stats
        </h2>
        {asOf && <FreshnessBadge freshness={{ kind: "asof", at: new Date(`${asOf}T21:00:00Z`) }} />}
      </div>
      <StatGrid items={items} columns={3} className="max-sm:grid-cols-2" />
    </section>
  );
}

function About({ security }: { security: Security }) {
  const facts: StatItem[] = [
    { label: "Sector", value: security.sector ?? "—" },
    { label: "Industry", value: security.industry ?? "—" },
    { label: "Employees", value: security.employees ? formatCompact(security.employees, 1) : "—" },
    { label: "Listed since", value: security.ipo_date ?? "—" },
    { label: "Country", value: security.country ?? "—" },
    { label: "CIK", value: security.cik ?? "—" },
  ];
  return (
    <section aria-labelledby="about" className="rounded-card border border-subtle bg-surface p-4">
      <h2 id="about" className="mb-3 text-body font-semibold text-primary">
        About {security.name}
      </h2>
      {security.description ? (
        <p className="mb-4 line-clamp-6 text-body text-secondary">{security.description}</p>
      ) : (
        <p className="mb-4 text-body text-tertiary">
          No company description from {security.profile_provider ?? "the profile provider"}.
        </p>
      )}
      {security.type !== "etf" && (
        <StatGrid items={facts} columns={3} className="max-sm:grid-cols-2" />
      )}
      {security.website && (
        <a
          href={security.website}
          target="_blank"
          rel="noreferrer noopener"
          className="mt-3 inline-flex items-center gap-1 text-dense text-accent hover:underline"
        >
          {security.website.replace(/^https?:\/\//, "")}
          <ExternalLink aria-hidden className="size-3" />
        </a>
      )}
    </section>
  );
}

function Rail() {
  const navigate = useNavigate();
  const addKey = (provider?: string) =>
    void navigate({ to: "/setup", search: provider ? { step: "keys", provider } : {} });
  return (
    <aside aria-label="Signals" className="flex flex-col gap-4 xl:sticky xl:top-4 xl:self-start">
      <section className="rounded-card border border-subtle bg-surface p-4">
        <h2 className="mb-2 text-body font-semibold text-primary">Latest news</h2>
        <CapabilityGate
          missing
          capability="news.headlines"
          reason="Headlines and sentiment need a news provider. They arrive with the News module."
          unlockedBy={NEWS}
          onAddKey={addKey}
        />
      </section>
      <section className="rounded-card border border-subtle bg-surface p-4">
        <h2 className="mb-2 text-body font-semibold text-primary">Supply chain</h2>
        <EmptyState
          title="Graph arrives in Phase 2"
          description="Suppliers and customers, tier 1 to 3, with cited evidence."
        />
      </section>
    </aside>
  );
}

function Later({ tab }: { tab: (typeof TABS)[number] }) {
  return (
    <div className="rounded-card border border-subtle bg-surface p-8">
      <EmptyState
        title={`${tab.label} arrives in ${"arrives" in tab ? tab.arrives : "a later release"}`}
        description="The Overview tab has the chart, key stats and profile today."
      />
    </div>
  );
}

export function TickerSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading security">
      <div className="flex items-end gap-4">
        <Skeleton className="size-10 rounded-button" />
        <Skeleton className="h-9 w-40" />
        <Skeleton className="h-9 w-32" />
      </div>
      <Skeleton className="h-8 w-[36rem] max-w-full" />
      <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
        <div className="flex flex-col gap-4">
          <Skeleton className="h-[22rem] w-full rounded-card" />
          <div className="rounded-card border border-subtle bg-surface p-4">
            <SkeletonText lines={4} />
          </div>
        </div>
        <div className="rounded-card border border-subtle bg-surface p-4">
          <SkeletonText lines={8} />
        </div>
      </div>
    </div>
  );
}

export function TickerPage({
  symbol,
  tab,
  onTab,
}: {
  symbol: string;
  tab: TabId;
  onTab: (tab: TabId) => void;
}) {
  const query = useSecurity(symbol);
  const security = query.data?.data;

  useEffect(() => {
    if (security) useRecents.getState().add({ symbol: security.symbol, name: security.name });
  }, [security]);

  // `[` / `]` step through tabs (§4). The ref runs ahead of navigation so quick presses
  // each move one tab.
  const shown = useRef(tab);
  useEffect(() => {
    shown.current = tab;
  }, [tab]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target;
      if (
        t instanceof HTMLElement &&
        (t.isContentEditable || /INPUT|TEXTAREA|SELECT/.test(t.tagName))
      )
        return;
      if (e.key !== "[" && e.key !== "]") return;
      const i = TABS.findIndex((x) => x.id === shown.current);
      const next = TABS[(i + (e.key === "]" ? 1 : TABS.length - 1)) % TABS.length];
      if (!next) return;
      shown.current = next.id;
      onTab(next.id);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onTab]);

  if (query.isPending) return <TickerSkeleton />;
  if (query.error instanceof UnknownSymbolError)
    return (
      <EmptyState
        title={`No security called ${symbol.toUpperCase()}`}
        description="No provider lists this symbol. Search with ⌘K by ticker or company name."
      />
    );
  if (query.isError || !security)
    return (
      <ErrorState
        title="This security didn't load"
        detail="The request failed. Settings → Data health shows provider status."
        onRetry={() => void query.refetch()}
      />
    );

  const current = TABS.find((t) => t.id === tab) ?? TABS[0];
  return (
    <div className="flex flex-col gap-4">
      {!security.active && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-card border border-subtle bg-surface px-4 py-2 text-dense text-secondary"
        >
          <TriangleAlert aria-hidden className="size-4 text-warn" />
          Delisted{security.delisted_at ? ` on ${security.delisted_at}` : ""}. Prices and filings
          stop at that date.
        </div>
      )}
      <Header security={security} />
      <nav
        role="tablist"
        aria-label={`${security.symbol} sections`}
        className="-mx-1 flex overflow-x-auto border-b border-subtle"
      >
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={t.id === current.id}
            onClick={() => onTab(t.id)}
            className={cn(
              "-mb-px shrink-0 border-b-2 border-transparent px-3 py-2 text-dense whitespace-nowrap text-secondary hover:text-primary",
              t.id === current.id && "border-accent font-medium text-primary",
            )}
          >
            {t.label}
          </button>
        ))}
      </nav>
      {current.id === "overview" ? (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
          <div className="flex min-w-0 flex-col gap-4">
            <PriceChart symbol={security.symbol} />
            <KeyStats security={security} />
            <About security={security} />
          </div>
          <Rail />
        </div>
      ) : (
        <Later tab={current} />
      )}
    </div>
  );
}
