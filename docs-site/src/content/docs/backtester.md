---
title: Factor backtester
description: Measure factor IC and quantile portfolio performance.
---

The backtester measures how well a factor predicts future returns using two standard quant methods: **Information Coefficient (IC)** and **quantile portfolio** performance.

Access it via the **Backtester** item in the left nav (keyboard shortcut: `B`).

## IC analysis

The Information Coefficient is the Spearman rank correlation between a factor's cross-sectional z-score on a given date and the forward return at a given horizon.

| Stat | Formula | Interpretation |
|------|---------|---------------|
| Mean IC | mean(IC series) | > 0.03 is considered useful for monthly rebalance |
| IC IR | mean(IC) / std(IC) | > 0.5 is good; > 1.0 is excellent |
| t-stat (NW) | Newey-West (5 lags) | Accounts for autocorrelation; > 2 is significant |

**Horizons:** 5, 21, and 63 trading days (≈ 1 week, 1 month, 1 quarter).

## Quantile portfolios

Stocks are sorted into N quintiles (default Q1–Q5) by factor z-score at each monthly rebalance date. Each quintile is equal-weighted. Transaction costs default to 10 bps one-way.

**Output stats per quantile:**

| Stat | Description |
|------|-------------|
| CAGR | Compound annual growth rate |
| Sharpe | Annualised Sharpe ratio (assuming 0% risk-free rate) |
| Ann. Vol | Annualised volatility |
| Max drawdown | Peak-to-trough |
| Turnover | Fraction of holdings replaced each rebalance |

The **Q5–Q1 spread Sharpe** is the headline quality metric for a long/short factor portfolio.

## Available factors

22 factors across 6 groups:

| Group | Factors |
|-------|---------|
| Quality | ROE, ROA, Accruals, Gross Margin, Asset Turnover |
| Value | P/E, P/B, EV/EBITDA, FCF Yield |
| Momentum | 12–1M momentum, 6–1M momentum, RSI-14 |
| Growth | Revenue Growth, EPS Growth, Margin Expansion |
| Risk | Beta, Low Vol, Debt/Equity |
| Composite | Cerno Score, Quality Score, Value Score, Momentum Score |

## Jupyter notebook

`cerno notebook` launches Jupyter Lab with a pre-configured client:

```bash
uv run cerno notebook          # default port 8888
uv run cerno notebook --port 9999
```

The startup cell imports `from cerno.client import duck, factor_scores` so you can query DuckDB directly alongside any custom Python analysis.

## Methodology reference

Full formula derivations are in [`docs/05-quant-methodology.md`](https://github.com/moh1tt/cerno/blob/master/docs/05-quant-methodology.md).
