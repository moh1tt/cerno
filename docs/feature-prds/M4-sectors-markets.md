# M4 — Sectors & Markets (Feature PRD)

**Phase:** 2 · **Depends on:** M1, M3

> Data note: full-universe heatmaps need daily bars for ~500 names. On free tiers this is backfilled once over a few days within budget (progress shown), then updated incrementally (one bulk/grouped daily call where the provider supports it, e.g. Polygon grouped daily). Sector ETFs (XLK, XLF, …) are always prioritized so sector views work on day one. Macro uses FRED (free).

## 1. Goal
A top-down view: where is money flowing, which sectors/industries/factors are leading, how healthy is market breadth, and what is the macro backdrop.

## 2. Screens

### 2.1 Markets Home
- SM-1 Index strip: SPY, QQQ, IWM, DIA, VIX, 10Y yield, DXY, WTI, Gold, BTC (reference only) — live sparklines.
- SM-2 **Treemap heatmap** of S&P 500 (size = mkt cap, color = % change, diverging color-blind-safe scale); drill sector → industry → stock; timeframe toggle 1D/1W/1M/YTD; color-by toggle (return, relative volume, sentiment surprise, factor score).
- SM-3 Top movers (gainers/losers/most active/unusual volume ≥ 3× ADV) filterable by universe.
- SM-4 Upcoming catalysts: earnings this week (with implied move v2), macro calendar (CPI, FOMC, NFP).

### 2.2 Sector Performance
- SM-10 11 sectors × periods (1D, 1W, 1M, 3M, YTD, 1Y) performance matrix, heat-colored, sortable.
- SM-11 Relative strength vs SPY line charts; RS-ratio vs RS-momentum **Relative Rotation Graph** (RRG) with 4 quadrants (Leading, Weakening, Lagging, Improving) and 8-week tails.
- SM-12 Industry drill-down (~70 industries): performance, breadth, median valuation, median factor scores, aggregate sentiment.
- SM-13 Sector earnings scorecard during earnings season: % beat EPS, % beat revenue, guidance raise/cut ratio, blended growth.
- SM-14 Sector fund flows proxied via sector ETF (XLK, XLF, …) shares outstanding changes.

### 2.3 Breadth & Internals
- SM-20 % of stocks above 50/200 DMA (S&P 500, R2000); advance/decline line; new highs − new lows; McClellan oscillator.
- SM-21 Equal-weight vs cap-weight spread (RSP/SPY).
- SM-22 Dispersion & average pairwise correlation (60-day) of S&P 500 constituents.

### 2.4 Factor Monitor
- SM-30 Daily long-short factor returns (top − bottom quintile, sector-neutral) for Value, Quality, Momentum, Low-Vol, Size, Growth, Sentiment, Revisions; cumulative chart; 1M/3M/YTD table.
- SM-31 Factor crowding indicator (valuation spread of long vs short leg; pairwise correlation within leg).
- SM-32 Factor regime classifier (risk-on/off) — informational.

### 2.5 Macro Dashboard
- SM-40 Rates: yield curve (3M–30Y) with today vs 1M/1Y ago; 2s10s and 3M10Y spread history.
- SM-41 Inflation (CPI, PCE, breakevens), labor (unemployment, claims), growth (ISM PMIs, GDPNow), credit spreads (HY OAS, IG OAS), Fed funds path. Source: FRED.
- SM-42 Macro sensitivity: each sector's rolling beta to 10Y yield change, USD, oil — shown as a table.

## 3. Acceptance criteria
- [ ] Treemap renders 500 tiles with live color updates at ≥ 30 fps (Canvas/WebGL, not SVG).
- [ ] RRG matches a reference computation within 1% on a fixed historical date.
- [ ] Factor returns pipeline runs nightly by 19:00 ET with history backfilled to 2005.
