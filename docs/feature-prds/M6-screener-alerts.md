# M6 — Screener, Watchlists & Alerts (Feature PRD)

**Phase:** 1 (watchlists), 2 (screener, alerts), 3 (backtest) · **Depends on:** M1, M3, M5

## 1. Goal
Let users find ideas, organize them, and be told — reliably, without noise — when something that matters happens.

## 2. Screener
| ID | Requirement |
|---|---|
| SC-1 | 200+ fields: price/technicals, fundamentals, valuation, factor percentiles, sentiment (score, surprise, buzz), graph (tier-1 customer count, top-customer concentration, exposure to theme X), events (earnings in N days). |
| SC-2 | Visual filter builder (chips: field · operator · value) **and** a text query mode: `quality_pct > 70 and ev_ebitda < industry_median and sentiment_surprise_z > 1`. Both round-trip. |
| SC-3 | Universe selector: All US, S&P 500, R1000, R2000, sector, watchlist, portfolio, "graph neighborhood of X (≤ 2 hops)". |
| SC-4 | Results grid: virtualized (TanStack Table + virtual), column chooser, sort, inline sparklines, heat-coloring, sticky ticker column, 10k rows smooth. |
| SC-5 | Save / share screens; preset library ("Quality at a reasonable price", "Post-earnings drift", "Insider cluster buys", "Oversold quality", "Hidden AI suppliers"). |
| SC-6 | Run over cached universe < 1 s (DuckDB over a nightly + intraday-refreshed wide "screen table" parquet). Results show coverage: "Screened 512 of 8,113 symbols with full data — backfill more ↗". |
| SC-7 | **Backtest (Phase 3):** periodic rebalance (W/M/Q), top-N or quantile, equal/cap weight, transaction cost bps, vs benchmark; outputs CAGR, vol, Sharpe, Sortino, max DD, turnover, hit rate, IC/IR, quintile spread chart. PIT data only; delisted included. |

## 3. Watchlists
- WL-1 Unlimited lists, drag-reorder, folders, color tags, notes per row.
- WL-2 Configurable columns (same field catalog as screener), live quotes.
- WL-3 Watchlist "pulse": today's events across the list, including tier-2/3 exposures.
- WL-4 Import from CSV / paste tickers.

## 4. Alerts
| ID | Requirement |
|---|---|
| AL-1 | Types: price (cross, % move, gap), technical (RSI, MA cross, 52W high/low, volume ≥ k×ADV), fundamental (new filing, estimate revision), factor (percentile crosses), sentiment (surprise z, buzz z), event (event types from M3), **graph** (event on any node within N hops with exposure ≥ x%). |
| AL-2 | Scope: single ticker, watchlist, portfolio, screen ("notify when a new name enters this screen"). |
| AL-3 | Channels: in-app (toast + inbox), OS desktop notifications (browser Notification API while a tab is open; `cerno` CLI tray/notify when headless), optional SMTP email (user's own server), Discord/Slack webhook, Telegram bot, ntfy.sh — each a small "notifier" plugin. |
| AL-4 | De-dupe and cooldown per alert (default 1/hour/ticker); daily digest option. |
| AL-5 | Evaluation engine: streaming rules on the in-process event bus for price/events; batch rules after jobs. P95 trigger-to-delivery < 5 s for streaming rules. Alerts only fire while Cerno is running — documented, with a tip to run it as a service (`cerno service install` creates a launchd/systemd unit, or Docker `restart: unless-stopped`). |
| AL-6 | Each alert notification links to the context (chart at trigger time, story, or graph path). |

## 5. Acceptance criteria
- [ ] Text query ↔ builder round-trip lossless for 50 sample queries.
- [ ] Alert engine evaluates 1,000 active rules against the live stream on a laptop with < 5 s latency and < 5% CPU.
- [ ] Backtest results for a reference momentum strategy match an independent pandas implementation within 0.5% CAGR.
