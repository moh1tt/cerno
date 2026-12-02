// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Home v0 (P1-08): index strip, today's movers from watchlists, upcoming earnings.
 */
import { Link, createFileRoute } from "@tanstack/react-router";
import { TrendingDown, TrendingUp } from "lucide-react";
import { useMemo } from "react";

import { DeltaBadge, EmptyState, Skeleton, cn, formatNumber } from "@cerno/ui";

import { useNewsFeed } from "../lib/api/use-news";
import { StoryCard } from "../news/story-card";

import { useEarningsCalendar } from "../lib/api/use-earnings";
import { useQuote, useQuoteBatch, useQuoteStore } from "../lib/live/quotes";
import { allWatchlistSymbols, useWatchlistStore } from "../watchlists/store";

export const Route = createFileRoute("/")({
  component: HomePage,
});

// ── Index strip (SPY, QQQ, IWM, VIX) ─────────────────────────────────────────

const INDEX_SYMBOLS = ["SPY", "QQQ", "IWM", "VIX"] as const;

function IndexTile({ symbol }: { symbol: string }) {
  const { quote, isLoading } = useQuote(symbol);
  if (isLoading) return <Skeleton className="h-14 w-28" />;
  if (!quote) return null;
  return (
    <div className="rounded-lg border border-subtle bg-surface-raised px-4 py-2.5">
      <Link
        to="/t/$symbol"
        params={{ symbol }}
        className="text-micro font-semibold text-secondary hover:text-accent"
      >
        {symbol}
      </Link>
      <div className="mt-0.5 text-section font-bold tabular-nums">{formatNumber(quote.last)}</div>
      <div className="mt-0.5">
        {quote.change_pct != null && (
          <DeltaBadge value={quote.change_pct * 100} kind="percent" glyph />
        )}
      </div>
    </div>
  );
}

function IndexStrip() {
  return (
    <section>
      <h2 className="mb-2 text-micro font-semibold uppercase tracking-widest text-tertiary">
        Market
      </h2>
      <div className="flex flex-wrap gap-3">
        {INDEX_SYMBOLS.map((sym) => (
          <IndexTile key={sym} symbol={sym} />
        ))}
      </div>
    </section>
  );
}

// ── Movers ────────────────────────────────────────────────────────────────────

interface Mover {
  symbol: string;
  last: number;
  change_pct: number;
}

function MoverRow({ mover, dir }: { mover: Mover; dir: "up" | "down" }) {
  return (
    <Link
      to="/t/$symbol"
      params={{ symbol: mover.symbol }}
      className="flex items-center justify-between gap-3 rounded-lg border border-subtle bg-surface-raised px-3 py-2 hover:border-accent"
    >
      <div className="flex items-center gap-2">
        {dir === "up" ? (
          <TrendingUp className="size-4 text-up" aria-hidden />
        ) : (
          <TrendingDown className="size-4 text-down" aria-hidden />
        )}
        <span className="font-semibold">{mover.symbol}</span>
      </div>
      <div className="flex items-center gap-3">
        <span className="tabular-nums text-secondary">{formatNumber(mover.last)}</span>
        <DeltaBadge value={mover.change_pct * 100} kind="percent" glyph />
      </div>
    </Link>
  );
}

function MoversSection({ symbols }: { symbols: string[] }) {
  useQuoteBatch(symbols);
  const quotes = useQuoteStore((s) => s.quotes);

  const { gainers, losers } = useMemo(() => {
    const movers: Mover[] = symbols
      .map((sym) => {
        const q = quotes[sym];
        if (!q || q.change_pct == null) return null;
        return { symbol: sym, last: q.last, change_pct: q.change_pct };
      })
      .filter((m): m is Mover => m !== null);

    movers.sort((a, b) => b.change_pct - a.change_pct);
    return {
      gainers: movers.slice(0, 5).filter((m) => m.change_pct > 0),
      losers: movers
        .slice()
        .sort((a, b) => a.change_pct - b.change_pct)
        .slice(0, 5)
        .filter((m) => m.change_pct < 0),
    };
  }, [symbols, quotes]);

  if (symbols.length === 0) {
    return (
      <EmptyState
        title="No symbols tracked"
        description="Add tickers to a watchlist to see today's movers here."
      />
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
      <div>
        <h3 className="mb-2 text-micro font-semibold uppercase tracking-widest text-tertiary">
          Gainers
        </h3>
        {gainers.length === 0 ? (
          <p className="text-body text-tertiary">No gainers yet today</p>
        ) : (
          <div className="flex flex-col gap-2">
            {gainers.map((m) => (
              <MoverRow key={m.symbol} mover={m} dir="up" />
            ))}
          </div>
        )}
      </div>
      <div>
        <h3 className="mb-2 text-micro font-semibold uppercase tracking-widest text-tertiary">
          Losers
        </h3>
        {losers.length === 0 ? (
          <p className="text-body text-tertiary">No losers yet today</p>
        ) : (
          <div className="flex flex-col gap-2">
            {losers.map((m) => (
              <MoverRow key={m.symbol} mover={m} dir="down" />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Upcoming earnings ─────────────────────────────────────────────────────────

function dateStr(d: Date): string {
  return d.toISOString().slice(0, 10);
}

const TIME_LABEL: Record<string, string> = {
  bmo: "BMO",
  amc: "AMC",
  dmh: "During",
  unknown: "",
};

const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function formatReportDate(dateString: string): string {
  const d = new Date(`${dateString}T12:00:00Z`);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const target = new Date(d);
  target.setHours(0, 0, 0, 0);
  const diff = Math.round((target.getTime() - today.getTime()) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  if (diff > 0 && diff < 7) return DAY_NAMES[d.getUTCDay()] ?? dateString;
  return dateString.slice(5); // MM-DD
}

function EarningsSection({ symbols }: { symbols: string[] }) {
  const today = useMemo(() => dateStr(new Date()), []);
  const nextWeek = useMemo(
    () => dateStr(new Date(new Date().setDate(new Date().getDate() + 7))),
    [],
  );
  const { data, isLoading } = useEarningsCalendar(today, nextWeek, symbols);

  if (isLoading) {
    return (
      <div className="flex flex-col gap-2">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    );
  }

  const events = data?.events ?? [];
  if (events.length === 0) {
    return (
      <p className="text-body text-tertiary">
        {symbols.length === 0
          ? "Add tickers to a watchlist to see earnings here."
          : "No earnings reports in the next 7 days for your watchlist symbols."}
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {events.map((e) => (
        <Link
          key={`${e.symbol}-${e.report_date}`}
          to="/t/$symbol"
          params={{ symbol: e.symbol }}
          className="flex items-center justify-between gap-3 rounded-lg border border-subtle bg-surface-raised px-3 py-2 hover:border-accent"
        >
          <div className="flex items-center gap-2">
            <span className="font-semibold">{e.symbol}</span>
            {e.estimated && (
              <span className="rounded bg-surface px-1 py-0.5 text-micro text-tertiary">est.</span>
            )}
          </div>
          <div className="flex items-center gap-3 text-body text-secondary">
            {e.eps_estimate != null && (
              <span className="tabular-nums">EPS est. {formatNumber(e.eps_estimate, 2)}</span>
            )}
            <span className={cn("text-micro", TIME_LABEL[e.time] ? "text-secondary" : "hidden")}>
              {TIME_LABEL[e.time]}
            </span>
            <span className="text-micro font-medium text-primary">
              {formatReportDate(e.report_date)}
            </span>
          </div>
        </Link>
      ))}
    </div>
  );
}

// ── Recent news ───────────────────────────────────────────────────────────────

function NewsSection({ symbols }: { symbols: string[] }) {
  const query = useNewsFeed(symbols, { limit: 8 });

  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-micro font-semibold uppercase tracking-widest text-tertiary">
          Recent news
        </h2>
        <Link to="/research" className="text-dense text-accent hover:underline">
          View all
        </Link>
      </div>

      {symbols.length === 0 ? (
        <EmptyState
          title="No symbols tracked"
          description="Add tickers to a watchlist to see news here."
        />
      ) : query.isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-20 w-full rounded-card" />
          ))}
        </div>
      ) : (query.data?.items ?? []).length === 0 ? (
        <p className="text-body text-tertiary">
          No recent news for your watchlist — headlines arrive within 5 minutes of the next sync.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          {(query.data?.items ?? []).map((item) => (
            <StoryCard key={item.id} item={item} showSymbols />
          ))}
        </div>
      )}
    </section>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export function HomePage() {
  const { lists } = useWatchlistStore();
  const watchlistSymbols = useMemo(() => allWatchlistSymbols(lists), [lists]);

  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-8 px-4 py-6 sm:px-6">
      <h1 className="sr-only">Cerno Home</h1>

      <IndexStrip />

      <section>
        <h2 className="mb-3 text-micro font-semibold uppercase tracking-widest text-tertiary">
          Today's movers
        </h2>
        <MoversSection symbols={watchlistSymbols} />
      </section>

      <section>
        <h2 className="mb-3 text-micro font-semibold uppercase tracking-widest text-tertiary">
          Upcoming earnings
        </h2>
        <EarningsSection symbols={watchlistSymbols} />
      </section>

      <NewsSection symbols={watchlistSymbols} />
    </main>
  );
}
