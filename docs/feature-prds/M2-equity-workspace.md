# M2 — Equity Workspace (Feature PRD)

**Phase:** 1–2 · **Depends on:** M1, partially M3/M5 · **The flagship screen — and the hero of the README GIF.**

> Every tab declares the capabilities it needs (e.g. Estimates → `estimates.consensus`). When a capability isn't configured, the tab still appears with a `CapabilityGate` empty state naming providers that unlock it (see `03-architecture.md §5.4`). Tabs built purely on SEC data (Financials, Filings, Ownership) work with zero keys.

## 1. Goal
The best single-stock research page on the internet: in 5 seconds the user knows *what it is, what it's doing, what's driving it, how it scores, and what it's connected to*. In 5 minutes they can go as deep as a sell-side initiation.

## 2. Layout (desktop, ≥1280 px)
```
┌──────────────────────────────────────────────────────────────────────────┐
│ HEADER: logo · ticker · name · exchange · price (live) · Δ · Δ% · AH     │
│ "What's moving it": top event chip + sentiment Δ   [☆ Watch] [🔔] [⋯]   │
├──────────────────────────────────────────────────────────────────────────┤
│ TABS: Overview · Chart · Financials · Valuation · Factors · Estimates ·   │
│       News & Sentiment · Graph · Ownership · Filings · Peers             │
├───────────────────────────────────────────────┬──────────────────────────┤
│  MAIN PANEL (tab content)                     │  RIGHT RAIL (sticky)     │
│                                               │  Key stats grid          │
│                                               │  Factor radar (8 axes)   │
│                                               │  Next earnings countdown │
│                                               │  Top 3 graph exposures   │
│                                               │  Copilot "Ask about AAPL"│
└───────────────────────────────────────────────┴──────────────────────────┘
```

## 3. Tabs & requirements

### 3.1 Overview
- EQ-1 Compact chart (1D/5D/1M/6M/YTD/1Y/5Y/Max) with event markers (earnings E, dividends D, splits S, major news ●).
- EQ-2 **Cerno Snapshot** card: 3 auto-generated bullet insights, each linked to its evidence (e.g. "Gross margin expanded 220 bps YoY, 94th pct in industry" → Financials). Deterministic templates first, LLM-polished optional.
- EQ-3 Business description, HQ, employees, CEO, IPO date, segments (revenue by segment & geography donut when available).
- EQ-4 Key stats: Mkt cap, EV, P/E (TTM/NTM), EV/EBITDA, P/S, FCF yield, Div yield, Beta (2Y weekly vs SPY), 52W range bar, Avg vol, Short interest % float, Days to cover.

### 3.2 Chart (pro charting)
- EQ-10 Use TradingView **Lightweight Charts** (Apache-2.0) for performance; candles/line/area/Heikin-Ashi.
- EQ-11 Indicators: SMA/EMA, VWAP, Bollinger, RSI, MACD, ATR, OBV, volume profile; max 6 simultaneous.
- EQ-12 Compare mode: overlay up to 5 tickers normalized to % from start.
- EQ-13 Drawing tools (v1.1): trendline, horizontal line, fib retracement; persisted per user.
- EQ-14 Crosshair synced across sub-panes; keyboard: `←/→` scroll, `+/-` zoom, `1-7` timeframes.

### 3.3 Financials
- EQ-20 Income / Balance / Cash Flow tables, Annual | Quarterly | TTM toggle, 10 periods, sticky first column.
- EQ-21 Each row: sparkline + YoY % + click → full-width bar chart with margin overlay.
- EQ-22 Common-size toggle (% of revenue / % of assets).
- EQ-23 "As-reported" vs "Standardized" toggle; footnote icon where restated.
- EQ-24 Export CSV/XLSX.

### 3.4 Valuation
- EQ-30 Multiples history bands: P/E, EV/EBITDA, EV/Sales, P/FCF over 5/10 yrs with ±1σ bands; current percentile.
- EQ-31 Peer multiples table (from Peers set) with median and z-score.
- EQ-32 **Reverse DCF**: implied 10-yr FCF growth at current price given WACC (user-adjustable).
- EQ-33 **Interactive DCF**: 3-stage model with sliders (growth, margin, WACC, terminal g); sensitivity table (WACC × g). Saved per user.

### 3.5 Factors
- EQ-40 8-factor scorecard: Value, Quality, Momentum, Growth, Low-Volatility, Size, Sentiment, Revisions — percentile vs **universe** and vs **industry** (toggle).
- EQ-41 Each factor expands to sub-metrics, their raw values, z-scores, and 3-yr percentile history line.
- EQ-42 Composite "Cerno Score" (0–100) with transparent weights; user can reweight; weights saved locally and shareable as a URL/JSON preset.
- EQ-43 Factor exposure (regression betas) to market, size, value, momentum, quality, low-vol — from returns-based model.
- See `05-quant-methodology.md` for definitions.

### 3.6 Estimates (capability-gated: `estimates.consensus`, `estimates.surprises` — FMP, Finnhub, Alpha Vantage; demo has synthetic)
- EQ-50 Consensus EPS/Revenue next Q, FY1, FY2; # analysts; high/low.
- EQ-51 Revision trend (30/60/90-day) chart; surprise history (beat/miss bars with post-earnings drift).
- EQ-52 Implied move from options (v2).

### 3.7 News & Sentiment → embeds M3 component scoped to ticker.
### 3.8 Graph → embeds M5 ego-graph scoped to issuer (tier-1 default, expand to 2/3).

### 3.9 Ownership
- EQ-70 Institutional holders top 20 with QoQ change; % inst. ownership trend. *(P1-07c: opt-in SEC 13F data sets; see decisions 2026-11-24.)*
- EQ-71 Insider transactions table + net insider buy/sell chart; cluster-buy detection flag.

### 3.10 Filings
- EQ-80 SEC filings list (10-K, 10-Q, 8-K, S-1, DEF 14A, 4, 13D/G) with type filters.
- EQ-81 Inline reader with section navigation (Item 1A Risk Factors, Item 7 MD&A).
- EQ-82 **Diff view**: risk-factor changes vs prior 10-K highlighted (added/removed sentences).
- EQ-83 "Ask this filing" → Copilot with page citations.

### 3.11 Peers
- EQ-90 Auto peer set = same industry ∩ similar size ∪ graph competitors ∪ return-correlation top-N; user-editable.
- EQ-91 Comparable table with configurable columns; heat-colored percentiles.

## 4. States
- Loading: skeletons matching final layout (no spinners in main area).
- Delisted securities: banner, chart ends at last trade, still researchable.
- Missing data: em-dash with tooltip "Not reported by company" vs "No configured provider has this — add one ↗".

## 5. Performance budgets
- Header + chart above-the-fold < 800 ms from local cache (route data prefetched on `⌘K` highlight; first-ever open of an uncached ticker < 2.5 s on free providers, with skeletons).
- Each tab lazily loaded; tab switch < 150 ms with prefetch on hover.

## 6. Acceptance criteria
- [ ] All 11 tabs render for AAPL, a small-cap (e.g. any R2000 name), an ADR (TSM) and an ETF (ETF gets a reduced tab set: Holdings, Sector weights, Flows).
- [ ] Every number in the Snapshot and Factor tabs is clickable to its source/definition.
- [ ] DCF recomputes on slider drag at ≥ 30 fps.
- [ ] Lighthouse performance ≥ 90 on the Overview tab.
- [ ] With zero keys, a non-demo ticker (e.g. any S&P 500 name) renders Overview (SEC profile), Financials, Filings and Ownership; other tabs show capability gates, never errors.
