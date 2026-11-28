// SPDX-License-Identifier: AGPL-3.0-or-later
import { ExternalLink } from "lucide-react";

import { DeltaBadge, cn } from "@cerno/ui";

import type { NewsItem } from "../lib/api/use-news";

// --- helpers ------------------------------------------------------------------

function timeAgo(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function sourceLabel(provider: string): string {
  const MAP: Record<string, string> = {
    marketaux: "Marketaux",
    ir_rss: "IR RSS",
    reddit: "Reddit",
    sec_edgar: "SEC EDGAR",
    finnhub: "Finnhub",
    fmp: "FMP",
    tiingo: "Tiingo",
    alpaca: "Alpaca",
  };
  return MAP[provider] ?? provider;
}

const EVENT_COLORS: Record<string, string> = {
  earnings_beat: "bg-up/10 text-up",
  earnings_miss: "bg-down/10 text-down",
  earnings_results: "bg-accent/10 text-accent",
  guidance_raised: "bg-up/10 text-up",
  guidance_cut: "bg-down/10 text-down",
  analyst_upgrade: "bg-up/10 text-up",
  analyst_downgrade: "bg-down/10 text-down",
  price_target_raised: "bg-up/10 text-up",
  price_target_cut: "bg-down/10 text-down",
  m_a: "bg-accent/10 text-accent",
  offering: "bg-warn/10 text-warn",
  buyback: "bg-up/10 text-up",
  dividend_change: "bg-accent/10 text-accent",
  executive_change: "bg-secondary/10 text-secondary",
  product_launch: "bg-accent/10 text-accent",
  regulatory: "bg-warn/10 text-warn",
  legal: "bg-warn/10 text-warn",
  cyber_incident: "bg-down/10 text-down",
  contract_win: "bg-up/10 text-up",
  layoffs: "bg-warn/10 text-warn",
};

// --- component ----------------------------------------------------------------

interface StoryCardProps {
  item: NewsItem;
  /** Show ticker chips (for feed pages; hide on ticker page where symbol is obvious). */
  showSymbols?: boolean;
  className?: string;
}

export function StoryCard({ item, showSymbols = true, className }: StoryCardProps) {
  const sentiment = item.sentiment ?? null;

  return (
    <article
      className={cn(
        "group relative flex flex-col gap-1.5 rounded-card border border-subtle bg-surface",
        "p-3 transition-colors duration-(--duration-hover) hover:border-accent/40",
        className,
      )}
    >
      {/* header row: event tag + time + source */}
      <div className="flex items-center gap-2 text-micro text-tertiary">
        {item.event_label && (
          <span
            className={cn(
              "shrink-0 rounded-button px-1.5 py-0.5 text-micro font-medium",
              EVENT_COLORS[item.event_type ?? ""] ?? "bg-surface-raised text-secondary",
            )}
          >
            {item.event_label}
          </span>
        )}
        <span className="shrink-0">{timeAgo(item.published_at)}</span>
        <span className="truncate">{sourceLabel(item.provider)}</span>
        {sentiment !== null && Math.abs(sentiment) >= 0.1 && (
          <DeltaBadge value={sentiment} kind="absolute" glyph className="ml-auto shrink-0" />
        )}
      </div>

      {/* headline */}
      <a
        href={item.url}
        target="_blank"
        rel="noreferrer noopener"
        className="line-clamp-2 text-body font-medium text-primary hover:text-accent"
      >
        {item.title}
        <ExternalLink
          aria-hidden
          className="ml-1 inline size-3 align-baseline text-tertiary opacity-0 transition-opacity group-hover:opacity-100"
        />
      </a>

      {/* summary */}
      {item.summary && (
        <p className="line-clamp-2 text-dense text-secondary">{item.summary}</p>
      )}

      {/* ticker chips */}
      {showSymbols && item.symbols.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {item.symbols.slice(0, 6).map((sym) => (
            <span
              key={sym}
              className="rounded-button bg-surface-raised px-1.5 py-0.5 font-mono text-micro text-secondary"
            >
              {sym}
            </span>
          ))}
        </div>
      )}
    </article>
  );
}
