# M7 — Portfolio & Risk (Feature PRD)

**Phase:** 3 · **Depends on:** M1, M4 (factor returns), M5 (graph)

## 1. Goal
Show the user what they *really* own: returns, factor tilts, concentration, and hidden supply-chain dependencies — then let them stress it.

## 2. Requirements
| ID | Requirement |
|---|---|
| PF-1 | Create portfolios manually or via CSV (ticker, qty, cost, date) with import presets for common broker exports (Fidelity, Schwab, IBKR Flex, Robinhood, Zerodha) maintained as community mappings. Data stays local. Broker sync via aggregator APIs is a possible v2 plugin using the user's own credentials. |
| PF-2 | Transactions ledger → positions, realized/unrealized P&L, TWR & MWR (IRR), dividends. |
| PF-3 | Performance vs benchmark (SPY default), rolling returns, drawdown chart, calendar heatmap of monthly returns. |
| PF-4 | Allocation: by sector, industry, country, market cap bucket, factor quintile. |
| PF-5 | **Factor exposure:** holdings-based (weighted factor z-scores) and returns-based (regression on factor returns from M4). Show active exposure vs benchmark. |
| PF-6 | **Risk:** ex-ante vol (factor covariance + specific risk), beta, VaR/CVaR 95/99 (historical + parametric), marginal contribution to risk per position, correlation matrix heatmap. |
| PF-7 | **Graph exposure:** aggregate tier-1/2/3 exposure to every node; top "hidden dependencies" (nodes not held but to which portfolio exposure is high, e.g. TSMC, ASML); geographic supply exposure. |
| PF-8 | **Scenarios:** historical (2008 GFC, 2020 COVID, 2022 rate shock) replay; factor shocks (Momentum −3σ); custom node shock ("TSM −20%") via graph propagation; macro shocks (10Y +100 bps) via sector macro betas. |
| PF-9 | Portfolio feed: events on holdings + graph-propagated events ranked by $-impact estimate. |
| PF-10 | Export: PDF one-pager (holdings, performance, exposures, top risks) rendered locally; CSV/parquet export of all analytics. |

## 3. Acceptance criteria
- [ ] TWR matches a reference calculation within 1 bp on test portfolios.
- [ ] Risk decomposition sums to total (marginal contributions add up within 0.1%).
- [ ] Node-shock scenario completes < 2 s for a 50-position portfolio.
