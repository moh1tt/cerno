# Cerno — Quant Methodology

> Every metric Cerno shows is defined here. This file also seeds the in-app and docs-site methodology pages; each factor degrades gracefully (a factor is computed from whichever sub-metrics have data, and shows coverage). Implementation lives in `py/cerno_quant`. Rule zero: **point-in-time data, survivorship-free universe, no look-ahead, documented formulas.**

## 1. Universe & data hygiene
- **Base universe:** US-listed common stocks + ADRs, price ≥ $2, 20-day median $ volume ≥ $1M, mkt cap ≥ $100M. Recomputed monthly with history (delisted names retained).
- **Fundamentals lag:** use a fundamental value only after `filed_at` (+1 trading day for signal use). TTM = sum of last 4 quarters available as-of date.
- **Winsorize** raw metrics at 1st/99th percentile cross-sectionally per date before z-scoring.
- **Z-score:** `z = (x − median) / (1.4826 · MAD)` (robust), clipped to ±3.
- **Percentile:** rank within universe and within industry (industries with < 8 members fall back to sector).
- **Sector-neutral** variants: z-score computed within sector.
- Financials (banks/insurers) and REITs use adapted metrics (P/B, P/TBV, ROE, FFO) — flagged in UI.

### 1.1 Price adjustments & market cap (MD-32, MD-44; `cerno.quant.adjust`)
- Bars are stored **raw**. A bar on day `d` is adjusted by every corporate action with ex-date `> d`; factors multiply.
- **Split** of `r` new shares per old share (4-for-1: `r = 4`; 1-for-10 reverse: `r = 0.1`): price × `1/r`, volume × `r`.
- **Dividend** `D` (cash per share as paid) with `C` = raw close of the last session before the ex-date: price × `(1 − D/C)` (total-return series only). `D` and `C` are both as of that day, so no split correction is needed. Dividends with no prior close or `D ≥ C` are skipped.
- `split` series = split factors only; `total` = split × dividend factors; `raw` = none.
- **Market cap** on day `d` = raw close × the issuer's cover-page shares outstanding (all classes) from the latest filing public on or before `d` (filing date in New York time; as-of date when no filing date). Multi-class issuers are priced at the listing's close (an approximation).
- **Intraday** minutes use the same factors by their New York date. 5m/15m/1h bars bucket New York time from the 09:30 open (`time_bucket`, origin 09:30), so the last hourly bar is 15:30–16:00: open = first minute's open, high/low = max/min, close = last minute's close, volume = sum. Regular session (09:30–15:59 start times) unless extended hours are asked for.

## 2. Factor definitions (composites = mean of available sub-metric z-scores, then re-z-scored)

### Value
| Metric | Formula |
|---|---|
| Earnings yield | EBIT_TTM / EV |
| FCF yield | (CFO − CapEx)_TTM / Mkt cap |
| Book-to-price | Book equity / Mkt cap |
| Sales-to-EV | Revenue_TTM / EV |
| Forward E/P | NTM EPS consensus / Price (when an `estimates.*` capability is configured) |

### Quality
| Metric | Formula |
|---|---|
| ROIC | NOPAT_TTM / avg(Invested capital) ; NOPAT = EBIT·(1 − t), t = min(max(eff. tax rate, 0), 35%) |
| Gross profitability | Gross profit_TTM / Total assets (Novy-Marx) |
| Accruals (−) | (Net income − CFO)_TTM / avg Total assets |
| Leverage (−) | Net debt / EBITDA_TTM |
| Earnings stability | −σ(quarterly ROE over 5 yrs) |
| Piotroski F-score | 9 binary signals (scaled 0–1) |

### Momentum
| Metric | Formula |
|---|---|
| 12-1 momentum | Total return t−252 → t−21 |
| 6-1 momentum | t−126 → t−21 |
| Residual momentum | 12-1 return of residuals from 36-month regression on market & sector |
| 52-week-high proximity | Price / 52W high |

### Growth
Revenue growth YoY (TTM), EPS growth YoY, 3-yr revenue CAGR, gross-margin change YoY, R&D intensity trend.

### Low Volatility
−σ(daily returns, 252 d); −β (weekly, 2 yrs vs SPY, Vasicek-shrunk toward 1: `β_s = 0.67·β + 0.33`); −idiosyncratic vol.

### Size
−log(Mkt cap). (Shown as information; not "good/bad".)

### Sentiment (from M3)
- `sent_level` = 30-day importance-weighted mean entity sentiment.
- `sent_surprise` = (7-day mean − 90-day mean) / 90-day σ.
- `buzz_z` = (7-day mention count − 90-day mean) / σ — direction-agnostic; used as conditioning, not ranking.
- Short interest change (−), insider net buying (cluster buys = ≥3 insiders in 30 days).

### Revisions (when an `estimates.*` capability is configured)
- EPS revision ratio: (#up − #down) / #estimates, 90 days, FY1.
- Consensus change: ΔFY1 EPS over 30/90 days / |price|.
- Earnings surprise (SUE): (Actual − Consensus) / σ(past 8 surprises); post-earnings drift window flag.

### Cerno Score (composite)
`Score = Φ( Σ w_f · z_f )` scaled to 0–100, default weights: Quality 0.25, Value 0.20, Momentum 0.20, Revisions 0.15, Growth 0.10, Sentiment 0.10 (Low-vol & Size excluded by default). Weights are **published** and **user-adjustable**. Score is descriptive, not a recommendation.

## 3. Signal research & validation (backtester standards)
- **IC:** Spearman rank corr of signal (t) with forward return (t+1 → t+h), h ∈ {5, 21, 63} days; report mean IC, IC IR (mean/σ), t-stat with Newey-West.
- **Quantile spread:** Q5 − Q1 returns, sector-neutral and not; monthly rebalance.
- **Turnover** and break-even transaction cost.
- **Decay:** IC by horizon.
- **Robustness:** sub-periods (pre/post 2015, 2020, 2022), size buckets, exclusion of microcaps.
- **Multiple-testing guard:** show # of variants tried; deflated Sharpe ratio for user strategies.
- Costs: default 10 bps one-way large cap, 25 bps small cap; slippage optional.
- Benchmarks: SPY, equal-weight universe, sector ETF.

## 4. Risk model (Phase 3)
- **Factors:** Market, 11 sectors, Size, Value, Momentum, Quality, Low-Vol, Growth (style factors = daily cross-sectional regression of returns on z-scores, WLS by √mkt cap → factor returns).
- **Covariance:** exponentially weighted (half-life 90 d for vol, 180 d for corr), Newey-West adjusted; eigenfactor adjustment optional.
- **Specific risk:** EWMA of residual variance, Bayesian-shrunk toward size-bucket mean.
- **Portfolio risk:** `σ²_p = wᵀ(BFBᵀ + D)w`; marginal contribution `MCR_i = (Σw)_i / σ_p`; contributions sum to σ_p.
- **VaR/CVaR:** historical (2-yr window, 1-day & 10-day) + parametric (from model).

## 5. Technical & market-internals metrics
RSI(14, Wilder), MACD(12,26,9), Bollinger(20,2), ATR(14), ADX(14), OBV, VWAP (session), relative volume = vol / 20-d ADV at same time of day, gap %, 52W high/low distance, % above 50/200 DMA, A/D line, McClellan (19/39 EMA of net advances), RRG: RS-Ratio = 100 + z(EMA-smoothed price ratio vs benchmark), RS-Momentum = 100 + z(rate of change of RS-Ratio) — document smoothing windows (10/40 weeks style for weekly).

## 6. Relationship graph quant

### 6.1 Edge weight normalization
For a `SUPPLIES` edge S → C:
- `w_rev = rev_share_S(C)` (fraction of S revenue from C) — downstream dependence of S on C.
- `w_cogs = est_share_C(S)` (fraction of C's COGS from S) — upstream dependence of C on S. When unknown, estimate `≈ (rev_S→C) / COGS_C` where `rev_S→C = w_rev · Revenue_S`.
- Missing weights: impute by median of same edge type in the industry pair, flag as `imputed`, confidence × 0.6.

### 6.2 Exposure through paths
Exposure of center A to node Z along path `p = (A = n0, n1, …, nk = Z)`:
`E(p) = Π_{i} w(n_i, n_{i+1}) · Π_{i} c(n_i, n_{i+1})`
Total exposure `E(A, Z) = 1 − Π_p (1 − E(p))` over top-k simple paths (noisy-OR avoids double counting > 1). Tier = min path length.

### 6.3 Shock propagation
Given a shock `s_Z` (return or "disruption" severity) on node Z, the first-order expected return impact on A:
`ΔR_A = β_prop · Σ_p sign(p) · E(p) · s_Z · λ^{len(p)−1}`
- `λ` = per-hop damping (default 0.5; calibrate).
- `sign(p)`: customer shock propagates positively to suppliers (demand); competitor shock propagates negatively (share shift) — competitor edges only at tier-1.
- `β_prop` calibrated empirically: regress supplier abnormal returns on customer earnings-day abnormal returns (event study, [0,+1] and [+2,+20] windows). Literature: Cohen & Frazzini (2008) "Economic Links and Predictable Returns" — customer returns predict supplier returns with lag, evidence of limited attention.
- **Priced-in ratio** = actual abnormal return of A since event / ΔR_A predicted. Values ≪ 1 flag potential under-reaction → surfaced in RG-7 lead-lag monitor (informational).

### 6.4 Lead-lag & inferred edges
- Rolling 252-day cross-correlation of daily abnormal returns at lags 1–5; significance by bootstrap.
- Granger causality tests on weekly returns; Benjamini-Hochberg FDR control across pairs.
- Co-mention PMI from news; embedding similarity of business descriptions.
- These create `inferred_statistical` candidate edges only (confidence ≤ 0.5), never displayed as fact.

### 6.5 Graph-level analytics
- Centrality (weighted PageRank on supply edges) → "systemically important suppliers".
- Supplier concentration HHI per issuer; customer HHI.
- Geographic exposure: aggregate tier-1/2 supplier weights by country.
- Portfolio hidden dependencies: `Σ_holding w_h · E(h, Z)` for all Z not held.

## 7. Sentiment methodology
- Doc → entity mentions → per-entity sentence windows → sentiment ∈ [−1, 1] (P(pos) − P(neg)).
- Importance weighting (M3 NS-5) and source credibility weights (wire > major outlet > blog > social).
- Daily aggregation in ET calendar with cutoff 16:00 ET (after-close news belongs to next trading day for signal purposes).
- Validation: event study of sentiment surprise deciles vs next 1/5/21-day abnormal returns; publish IC in the methodology page in-app.

## 8. Valuation methods
- **DCF (3-stage):** explicit FCFF forecast years 1–5 (user drivers), fade years 6–10 linear to terminal growth, terminal value Gordon growth; WACC = `E/V·(r_f + β·ERP) + D/V·r_d·(1−t)`; defaults: r_f = current 10Y, ERP = 5.0%, β shrunk.
- **Reverse DCF:** solve for constant FCF growth over 10 yrs that equates DCF value to current EV (bisection).
- **Multiples:** historical band = rolling 5-yr mean ± σ; peer z-score.
- **Implied expectations panel:** shows market-implied growth vs historical 5-yr growth vs consensus.

## 8a. Ownership (EQ-70, EQ-71; `cerno.quant.institutions`, `cerno.quant.insiders`)
- **13F position** of a manager in a quarter = Σ share lines (SSHPRNAMTTYPE = SH, no PUTCALL) of its effective report: the latest original or restatement filed by the cutoff, plus every "new holdings" amendment filed after it. Same-day reports: the later accession number wins. A report counts from the end of its filing date (New York).
- **Complete quarter:** its 45-day filing deadline has passed at the cutoff and a loaded data set covers that deadline.
- `inst_ownership` = Σ 13F shares across the issuer's share classes at quarter end ÷ cover-page shares outstanding nearest quarter end (within 120 days). Can exceed 100% (lent shares are reported by both sides).
- `inst_holder_change` = shares this quarter − shares the previous complete quarter (0 if not reported). Status: new (none before, though the manager reported other share positions), added, reduced, unchanged, or unreported (the manager's previous effective report has no share positions at all, e.g. an empty or missing report; the change is unknown). Sold out counts only managers that reported share positions this quarter.
- **Values in thousands:** a position whose price (value ÷ shares) is between 1/3000 and 1/300 of the median price that ≥ 5 managers report for the same CUSIP and quarter is scaled × 1,000 (some filers still report thousands after 2023).
- Insiders: see §2 Sentiment (cluster buys = ≥ 3 insiders in 30 days; only codes P and S count).

## 9. Performance metrics (portfolio & backtest)
CAGR, annualized vol (√252), Sharpe (excess over T-bill), Sortino, Calmar, max drawdown & duration, hit rate, beta/alpha vs benchmark (OLS on daily excess), tracking error, information ratio, up/down capture, TWR (daily chain-linking, cash-flow-adjusted), MWR/IRR.

## 10. Governance
- Each metric has a `metric_id`, version, formula text, and code reference; UI "ⓘ" pulls from this registry.
- Changes to factor definitions bump version; historical scores recomputed and the change noted in a changelog visible to users.
