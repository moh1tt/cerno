// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Story } from "@ladle/react";

import { Button } from "../components/button";
import { CapabilityGate } from "../components/capability-gate";
import { FreshnessBadge } from "../components/freshness-badge";
import { Monogram } from "../components/monogram";
import { ProviderBadge } from "../components/provider-badge";
import { EmptyState, ErrorState, Skeleton, SkeletonText } from "../components/states";
import { StatusBar } from "../components/status-bar";
import { LogoMark, Wordmark } from "../components/wordmark";

export const Freshness: Story = () => (
  <div className="flex flex-wrap items-center gap-3">
    <FreshnessBadge
      freshness={{ kind: "realtime" }}
      provider={{ id: "finnhub", name: "Finnhub" }}
      fetchedAt={new Date()}
    />
    <FreshnessBadge
      freshness={{ kind: "delayed", minutes: 15 }}
      provider={{ id: "alpaca", name: "Alpaca" }}
    />
    <FreshnessBadge freshness={{ kind: "eod" }} />
    <FreshnessBadge freshness={{ kind: "asof", at: new Date() }} />
    <FreshnessBadge freshness={{ kind: "demo" }} provider={{ id: "demo", name: "Demo data" }} />
  </div>
);

export const Providers: Story = () => (
  <div className="flex flex-col gap-2">
    {(
      [
        ["finnhub", "Finnhub", "Real-time"],
        ["sec_edgar", "SEC EDGAR", "As of filing"],
        ["fmp", "FMP", "EOD"],
        ["demo", "Demo data", "Simulated"],
      ] as const
    ).map(([id, name, detail]) => (
      <ProviderBadge key={id} id={id} name={name} detail={detail} />
    ))}
  </div>
);

export const Monograms: Story = () => (
  <div className="flex flex-wrap items-center gap-3">
    {["AAPL", "MSFT", "NVDA", "BRK-B", "SPY", "KO", "JPM", "XOM"].map((t) => (
      <span key={t} className="inline-flex items-center gap-1.5 text-dense text-primary">
        <Monogram id={t} />
        {t}
      </span>
    ))}
    <Monogram id="NVDA" size="xs" />
    <Monogram id="NVDA" size="md" />
  </div>
);

export const Gate: Story = () => (
  <div className="grid max-w-3xl grid-cols-2 gap-4">
    <CapabilityGate
      missing
      capability="news.headlines"
      reason="Headlines need a news provider."
      unlockedBy={[
        { id: "finnhub", name: "Finnhub", note: "free key" },
        { id: "marketaux", name: "Marketaux", note: "free key" },
      ]}
      onAddKey={() => {}}
    />
    <CapabilityGate
      missing
      capability="ownership.institutions"
      reason="13F holders arrive with a later release."
    />
  </div>
);

export const States: Story = () => (
  <div className="grid max-w-3xl grid-cols-3 gap-4">
    <div className="rounded-card border border-subtle bg-surface p-4">
      <Skeleton className="mb-3 h-7 w-32" />
      <SkeletonText lines={4} />
    </div>
    <div className="rounded-card border border-subtle bg-surface">
      <EmptyState
        title="No alerts yet"
        description="Alerts you create show up here."
        action={<Button size="sm">New alert</Button>}
      />
    </div>
    <div className="rounded-card border border-subtle bg-surface">
      <ErrorState detail="The provider didn't answer in time." onRetry={() => {}} />
    </div>
  </div>
);

export const StatusBars: Story = () => (
  <div className="flex max-w-4xl flex-col gap-3">
    <StatusBar
      market={{ state: "open" }}
      stream={{ state: "live", provider: "Finnhub", symbols: 18 }}
      jobs={{ running: 1, queued: 2 }}
      warnings={["FMP budget 92% used"]}
      version="0.1.0"
    />
    <StatusBar
      market={{ state: "pre" }}
      stream={{ state: "polling", provider: "Tiingo", detail: "every 6m", symbols: 3 }}
      version="0.1.0"
    />
    <StatusBar
      market={{ state: "open", label: "Market open · closes 1:00 PM" }}
      stream={{ state: "delayed", provider: "Alpaca", symbols: 30 }}
      version="0.1.0"
    />
    <StatusBar
      market={{ state: "closed", label: "Market closed · Thanksgiving Day" }}
      stream={{ state: "demo" }}
      version="0.1.0"
    />
  </div>
);

export const Brand: Story = () => (
  <div className="flex items-center gap-8">
    <Wordmark />
    <Wordmark className="[&_svg]:size-8 [&>span]:text-panel" />
    <LogoMark className="size-10" />
  </div>
);
