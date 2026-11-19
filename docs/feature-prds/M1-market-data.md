# M1 — Market Data Core & Provider Plugins (Feature PRD)

**Phase:** 0–1 (foundation) · **Depends on:** none · **Consumed by:** every module

## 1. Goal
One provider-agnostic data layer that works with **zero keys (demo + SEC)**, gets dramatically better with **free keys**, and scales up with **paid keys** — correct, point-in-time, cached, rate-limit-aware, and extensible by anyone through plugins.

## 2. User stories
- As a first-time user with no keys, I can explore a complete, alive-looking app on demo data within 3 minutes of cloning.
- As a user, I paste a free Finnhub key in the wizard, click **Test**, see ✓ and my limits, and my watchlist starts ticking live.
- As a user, I always see where a number came from and how fresh it is ("Finnhub · 2s ago", "SEC 10-Q filed 2026-10-30").
- As a user on free tiers, I never hit a provider's limit because Cerno budgets calls for me, and I see progress while history backfills.
- As a contributor, I can add a new provider by implementing a few typed methods and passing a contract test suite.
- As a quant, a backtest on 2015 data only uses fundamentals known in 2015.

## 3. Functional requirements

### 3.1 Provider plugins & routing
| ID | Requirement |
|---|---|
| MD-1 | Capability protocol set and plugin contract as in `03-architecture.md §5`. Built-in plugins: demo, sec_edgar, fred, finnhub, alpaca, fmp, tiingo, polygon, alphavantage, twelvedata, marketaux, reddit; LLM: ollama, anthropic, openai-compatible. |
| MD-2 | Plugins discovered via entry points (`cerno.providers`); third-party plugins installable with pip; listed in Settings → Providers with version, author, capabilities. |
| MD-3 | Per-capability priority lists with smart defaults; user can reorder by drag in Settings. |
| MD-4 | Fallback on error/429/timeout to next provider; circuit breaker (open 5 min after 5 consecutive failures). |
| MD-5 | Budget manager enforces per-minute/day/month limits declared by each plugin (overridable for paid plans). Remaining budget visible in Settings and Jobs panel. |
| MD-6 | Healthcheck per provider powering the wizard **Test** button: auth OK, plan detected (if API exposes it), sample call latency. |
| MD-7 | Keys from `.env` / env vars / wizard (encrypted at rest). Env vars take precedence and show as "managed by environment". |
| MD-8 | `meta` on every response: `{provider, fetched_at, delayed, missing_capabilities[]}`. |

### 3.2 Symbology & reference
| ID | Requirement |
|---|---|
| MD-10 | Internal stable `security_id` and `issuer_id`. Universe bootstrap from SEC `company_tickers_exchange.json` (free, no key) + provider reference data. Map CIK, FIGI (OpenFIGI free), provider symbols. |
| MD-11 | Ticker changes preserve history (FB→META = one security). |
| MD-12 | Issuer vs security split (GOOG/GOOGL → one issuer). Graph edges, fundamentals, news attach to issuer. |
| MD-13 | Classification: 11-sector / ~70-industry open taxonomy (`data/taxonomy/`), mapped from SIC codes (SEC, free) with curated overrides in the repo (contributors can fix). Avoid trademarked GICS naming. |
| MD-14 | Universe flags: ETF, ADR, active/delisted, index membership (S&P 500 list maintained in repo from public sources, with dates where known). |

### 3.3 Quotes & real-time
| ID | Requirement |
|---|---|
| MD-20 | `quotes.stream` over the best available WS plugin for the active interest set (open views ∪ watchlists ∪ portfolio), capped by provider symbol limits; overflow → snapshot polling within budget. |
| MD-21 | Last-state cache per symbol: last, bid/ask (if available), day OHLC, volume, change %, provider, timestamp. |
| MD-22 | Browser: single WS, multiplexed channels; server coalesces to ≤10 updates/s/symbol. |
| MD-23 | Badges: "Live (IEX)", "Live", "Delayed ~15m", "Polling 60s", "Demo". IEX-only feeds labeled since they're a single venue. |
| MD-24 | Market status & holiday calendar (NYSE schedule maintained in code, `exchange_calendars` lib). |
| MD-25 | Demo replay emits ticks for demo tickers in a loop, time-shifted to "now", so the UI is alive offline. |

### 3.4 Bars / history
| ID | Requirement |
|---|---|
| MD-30 | Daily bars: fetch on first open of a ticker (fast path: last 2 yrs) then background backfill to max available; parquet partitioned by symbol. |
| MD-31 | Intraday: rolling window (default 30 days 1m, configurable) for tracked symbols when an intraday-capable provider is configured. |
| MD-32 | Adjustments: raw, split-adjusted, total-return; factors stored separately. |
| MD-33 | Aggregations (5m/15m/1h/1W/1M) computed in DuckDB on read. |

### 3.5 Fundamentals
| ID | Requirement |
|---|---|
| MD-40 | **SEC XBRL company facts as baseline for every US issuer (free, no key)**, mapped to ~150 standardized line items via an open concept map in the repo (`data/xbrl_map.yaml`), contributor-maintainable. |
| MD-41 | Optional standardized fundamentals from FMP/others override or fill gaps; provenance kept per value. |
| MD-42 | **Point-in-time**: `period_end`, `filed_at`, `accession`, `is_restated`; every analytic query takes `as_of`. |
| MD-43 | Derived metrics in `cerno.quant` (see `05-quant-methodology.md`). |
| MD-44 | Shares outstanding history from XBRL `dei:EntityCommonStockSharesOutstanding`; market cap daily. |

### 3.6 Corporate actions, calendar, ownership
| ID | Requirement |
|---|---|
| MD-50 | Splits/dividends from configured providers; fallback to inferring splits from SEC 8-K + price jumps (flagged). |
| MD-51 | Earnings calendar (Finnhub/FMP/Alpha Vantage), fallback = estimate from prior filing cadence (flagged "estimated"). |
| MD-52 | Insider (Form 4) and 13F holdings parsed directly from SEC EDGAR (free). |

### 3.7 Data quality & transparency
| ID | Requirement |
|---|---|
| MD-60 | Validation checks (spikes > 8σ, non-positive prices, cross-provider disagreement > 2% on close) → flagged, not silently dropped. |
| MD-61 | Settings → **Data Health**: per dataset last update, rows, provider, failed checks; per provider budget usage. |
| MD-62 | `cerno sync <symbol|all> [--capability ...]` CLI for manual refresh; `cerno export` to parquet/CSV. |

## 4. API
```
GET  /api/v1/providers                         # installed, configured, health, budgets
POST /api/v1/providers/{id}/test               # healthcheck with supplied key
PUT  /api/v1/providers/{id}/config
GET  /api/v1/capabilities                      # capability -> active provider chain
GET  /api/v1/securities/search?q=apple
GET  /api/v1/securities/{symbol}
GET  /api/v1/quotes/snapshot?symbols=AAPL,MSFT
GET  /api/v1/bars/{symbol}?tf=1d&from=&to=&adjust=total
GET  /api/v1/fundamentals/{symbol}?statement=income&period=quarterly&as_of=
GET  /api/v1/calendar/earnings?from=&to=
GET  /api/v1/ownership/{symbol}/insiders | /institutions
GET  /api/v1/jobs  · WS /ws  {op:"sub", ch:["q:AAPL","b1m:AAPL","jobs","events"]}
```
Envelope: `{ data, meta: { provider, fetched_at, delayed, missing_capabilities } }`.

## 5. Acceptance criteria
- [ ] Fresh clone with no `.env`: app loads demo data; every top-level screen renders with content; demo ticks animate.
- [ ] With only SEC EDGAR (no keys): any US ticker shows profile, 10 yrs of financials, filings, insiders.
- [ ] Adding a Finnhub free key: watchlist of 20 symbols updates live < 1 s after trade (market hours).
- [ ] Simulated FMP 250/day budget is never exceeded across a 24 h run (test with fake clock).
- [ ] Killing the primary bars provider mid-session falls back transparently; badge shows the new provider.
- [ ] PIT property test: `as_of=2018-03-31` never returns a filing with `filed_at` later.
- [ ] Every built-in plugin passes the shared contract suite with recorded fixtures; `cerno plugin new provider` scaffold passes it out of the box with the stub.
