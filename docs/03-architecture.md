# Cerno — System Architecture & Tech Stack (Open-Source, Self-Hosted)

> Design goal: **a single process, a single data folder, one command.** No Postgres, no Redis, no Kafka on a user's laptop. Embedded storage, in-process scheduling, plugins for every data source, and a prebuilt web UI served by the same app. Heavier pieces (local LLM, NLP models) are opt-in profiles.

## 1. High-level architecture

```
  Browser (localhost:3000)
  React SPA (Vite) ── HTTP /api/* ──┐      ┌── WebSocket /ws (quotes, bars, events, job progress)
                                    ▼      ▼
  ┌────────────────────────── cerno (one Python process) ───────────────────────────┐
  │  FastAPI app: REST + WS + serves built SPA (static)                             │
  │                                                                                 │
  │  ┌─────────────┐  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐    │
  │  │ Capability  │  │ Scheduler    │  │ Event bus    │  │ Services            │    │
  │  │ Router      │◄─┤ (APScheduler │  │ (asyncio     │  │ quant · nlp · graph │    │
  │  │ + RateLimit │  │  + job queue)│  │  pub/sub)    │  │ screener · alerts   │    │
  │  │ + Cache     │  └──────────────┘  └──────────────┘  │ copilot (optional)  │    │
  │  └─────┬───────┘                                       └────────────────────┘    │
  │        │ provider plugins (Python entry points)                                  │
  │  ┌─────▼────────────────────────────────────────────────────────────────────┐    │
  │  │ demo · sec_edgar · fred · finnhub · alpaca · fmp · tiingo · polygon ·    │    │
  │  │ alphavantage · twelvedata · marketaux · reddit · stocktwits · ollama ·   │    │
  │  │ anthropic · openai · (community: eodhd, nse-india, …)                    │    │
  │  └──────────────────────────────────────────────────────────────────────────┘    │
  │                                                                                 │
  │  Storage (all under $CERNO_DATA_DIR, default ~/.cerno or /data in Docker):      │
  │   cerno.sqlite   app state: settings, watchlists, alerts, portfolios, notes     │
  │   market.duckdb  bars, fundamentals (PIT), factors, sentiment, graph tables     │
  │   parquet/       partitioned history cache (bars by symbol/year), snapshots     │
  │   vectors/       sqlite-vec (or LanceDB) embeddings for news/filings search     │
  │   docs/          cached filings/transcripts (compressed)                        │
  │   models/        downloaded ONNX models (FinBERT, embeddings)                   │
  └─────────────────────────────────────────────────────────────────────────────────┘
          optional sidecar (compose profile "llm"): Ollama  ← local Copilot & extraction
```

Why this shape:
- **Single user, single machine.** SQLite + DuckDB comfortably handle a full US universe of daily bars (~11k symbols × 20 yrs ≈ 55M rows, ~1–2 GB parquet) and are faster than a networked DB for analytics.
- **Zero ops.** Nothing to configure, back up = copy one folder.
- **Same code in Docker and `pipx`.** Docker is just a packaging of the Python app with the SPA baked in.
- **Escape hatch:** a `server` profile (v2) can swap SQLite→Postgres for small teams via SQLAlchemy; DuckDB stays for analytics.

## 2. Tech stack

| Layer | Choice | Why | Alternatives considered |
|---|---|---|---|
| **Frontend** | React 19 + TypeScript strict + **Vite** + **TanStack Router** | Static SPA, served by the Python app; no Node runtime needed at run time; fast dev | Next.js (needs Node server, RSC adds little for a local app) |
| **Styling / UI** | Tailwind CSS v4 + CSS-variable tokens + shadcn/ui (Radix) | Owned components, accessible, themeable | Mantine |
| **Motion** | `motion` (Framer Motion) | Premium micro-interactions | — |
| **Price charts** | TradingView Lightweight Charts v5 | Canvas, tiny, fast, Apache-2.0 (attribution required) | — |
| **Analytics charts** | visx + ECharts (treemap/heatmap canvas) | Design control + canvas perf | Recharts |
| **Graph viz** | Sigma.js v3 + Graphology (WebGL); d3-sankey | 10k+ nodes smoothly | Cytoscape.js |
| **Tables** | TanStack Table v8 + TanStack Virtual | Headless, virtualized | AG Grid |
| **Client data** | TanStack Query + Zustand | Cache, dedupe, WS store | — |
| **Command palette** | cmdk | Raycast/Linear feel | kbar |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (SQLite), DuckDB, Polars | Quant/NLP ecosystem, one language | — |
| **API contract** | OpenAPI → generated TS client (`openapi-typescript` + `openapi-fetch`) | End-to-end types | tRPC |
| **Scheduling/jobs** | APScheduler + a small persistent job table in SQLite (progress, retries) | No broker needed | Celery/Redis (too heavy), Dagster (too heavy for end users) |
| **Event bus** | In-process asyncio pub/sub | One process | Redis (server profile only) |
| **HTTP client** | httpx (async) + `aiolimiter` + tenacity | Rate limits & retries | — |
| **Quant** | Polars, NumPy, statsmodels, scikit-learn (light), own metrics | Standard | — |
| **NLP (optional extra `cerno[nlp]`)** | ONNX Runtime + `tokenizers`; FinBERT (quantized ONNX ~110 MB); `bge-small-en` embeddings (ONNX ~35 MB) | CPU-friendly, no PyTorch on user machines | spaCy for NER rules |
| **LLM (optional)** | Provider plugins: Ollama (local, default suggestion `qwen2.5:7b`/`llama3.1:8b`-class), Anthropic, OpenAI-compatible | User choice; local-first | — |
| **Vectors** | `sqlite-vec` | Embedded, single file | LanceDB |
| **Graph algorithms** | `rustworkx` (fast) / NetworkX fallback, tables in DuckDB | In-memory for ~100k edges | Neo4j (overkill locally) |
| **CLI** | Typer: `cerno up`, `doctor`, `keys`, `sync`, `plugin new`, `demo reset`, `export`, `notebook` | Great DX | — |
| **Packaging** | `uv` for Python (wheel bundles built SPA); pnpm for web; Docker multi-arch image on GHCR | `uvx cerno` and `docker run` both work | — |
| **Testing** | pytest + hypothesis + vcrpy (fixtures); Vitest + Testing Library; Playwright (E2E + visual) | — | — |
| **Docs site** | Astro Starlight (or Mintlify OSS alternative: Docusaurus) on GitHub Pages | Fast, beautiful, MDX | MkDocs Material |
| **CI/CD** | GitHub Actions: lint, typecheck, unit, contract, E2E on demo data, multi-arch image build, release-please, signed releases (cosign) | Industry standard | — |

## 3. Repository layout

```
cerno/
├── README.md  LICENSE  CONTRIBUTING.md  CODE_OF_CONDUCT.md  SECURITY.md  GOVERNANCE.md
├── THIRD_PARTY_NOTICES.md  CHANGELOG.md  CLAUDE.md
├── compose.yaml                 # default: cerno; profiles: llm (ollama), dev
├── Dockerfile                   # multi-stage: build web → bundle into python image
├── cerno                        # POSIX launcher script (./cerno up) ; cerno.ps1 for Windows
├── .env.example                 # every key, commented, with signup links
├── web/                         # Vite + React SPA
│   └── src/{routes,features,components,lib,stores}
├── packages/ui/                 # design system (tokens, components) + Ladle stories
├── src/cerno/                   # Python package
│   ├── app/                     # FastAPI: routers, ws, static serving
│   ├── core/                    # domain models, schemas, PIT utils, settings
│   ├── providers/               # capability protocols, router, rate limiter, cache
│   │   └── builtin/{demo,sec_edgar,fred,finnhub,alpaca,fmp,tiingo,polygon,...}
│   ├── storage/                 # sqlite models, duckdb schemas, parquet io, migrations
│   ├── jobs/                    # scheduler, job definitions (sync universe, bars, news…)
│   ├── quant/                   # factors, risk, valuation, backtest
│   ├── nlp/                     # entity linking, sentiment, events, extraction, llm.py
│   ├── graph/                   # dataset loader, extraction, fusion, exposure, propagation
│   ├── alerts/  copilot/  cli/
│   └── plugin_sdk/              # public, Apache-2.0 SDK for third-party plugins
├── data/
│   ├── demo/                    # bundled demo dataset (parquet + sqlite seed)
│   └── graph/                   # open relationship dataset (CSV/JSONL + evidence), CC BY 4.0
├── plugins-template/            # cookiecutter for external provider plugins
├── docs-site/                   # Starlight docs
├── e2e/                         # Playwright tests + visual baselines
├── scripts/                     # demo GIF recording, dataset build, release
└── .github/{workflows,ISSUE_TEMPLATE,PULL_REQUEST_TEMPLATE.md,CODEOWNERS,dependabot.yml}
```

## 4. Data providers — free-first matrix

> ⚠️ Free-tier limits change often; values are indicative as of late 2026. Each plugin declares its limits in code and the docs page `providers.md` is the maintained source. Users accept each provider's terms when they create a key; most free tiers are for personal, non-commercial use, which matches self-hosting.

### 4.1 Capability coverage (✅ good · 🟡 limited · — none)

| Provider | Key? | Real-time quotes | Daily bars | Intraday bars | Fundamentals | Estimates | News | Transcripts | Other | Free-tier notes |
|---|---|---|---|---|---|---|---|---|---|---|
| **Demo (bundled)** | No | Simulated replay | ✅ 50 tickers | ✅ | ✅ (SEC) | 🟡 synthetic | ✅ sample | 🟡 sample | Graph | Offline, always on |
| **SEC EDGAR** | No (User-Agent email) | — | — | — | ✅ XBRL as-reported | — | 8-K feed | — | Filings, Form 4, 13F, 10-K text | 10 req/s; public domain |
| **OpenFIGI** | No | — | — | — | — | — | — | — | FIGIs, security types (ADR/ETF) | 25 req/min keyless, 10 tickers/req |
| **FRED** | Free key | — | Macro series | — | — | — | — | — | Rates, inflation, spreads | Generous |
| **Finnhub** | Free key | ✅ WS trades (≤ 50 symbols) | paid | paid | 🟡 basic | 🟡 surprises only | ✅ company news | paid | Earnings calendar, peers, insider | ~60 calls/min |
| **Alpaca Market Data** | Free account | ✅ IEX WS (limited symbols) | ✅ | ✅ (IEX) | — | — | ✅ (Benzinga feed) | — | Reference, splits & dividends | IEX venue only on free; SIP history > 15 min old |
| **Financial Modeling Prep** | Free key | 🟡 | ✅ | 🟡 | ✅ standardized | 🟡 | ✅ | paid | Profiles, ratios, ETF holdings | ~250 calls/day free |
| **Tiingo** | Free key | 🟡 IEX | ✅ 30+ yrs | 🟡 | 🟡 | — | ✅ | — | — | Limited unique symbols/month |
| **Polygon.io / Massive** | Free key | — (paid) | ✅ (2 yrs free) | paid | 🟡 | — | ✅ | — | Splits, dividends, reference | ~5 calls/min free; paid plans unlock real-time |
| **Alpha Vantage** | Free key | 🟡 | ✅ | 🟡 | ✅ | — | ✅ + sentiment | 🟡 | Indicators, latest-trading-day quote | ~25 calls/day free |
| **Twelve Data** | Free key | 🟡 | ✅ | ✅ | 🟡 | — | — | — | Intl markets | ~800 calls/day |
| **Marketaux** | Free key | — | — | — | — | — | ✅ entity-tagged | — | — | ~100 req/day |
| **Reddit API** | Free app (OAuth) | — | — | — | — | — | Social | — | Mentions | Non-commercial; ~100 req/min |
| **StockTwits** | Varies | — | — | — | — | — | Social (labeled bull/bear) | — | — | Check current API access |
| **Ollama** | No (local) | — | — | — | — | — | — | — | LLM for Copilot & extraction | Needs ~8 GB RAM for 7–8B model |
| **Anthropic / OpenAI** | Paid key | — | — | — | — | — | — | — | LLM | Pay per token |

### 4.2 Recommended presets (wizard offers these)
- **"Zero keys"** → Demo + SEC EDGAR (fundamentals and filings for *any* US company, no key needed).
- **"Free starter" (≈5 min of signups)** → SEC EDGAR + FRED + Finnhub + Alpaca + FMP. Real-time watchlist quotes, daily history, fundamentals, news, macro.
- **"Free max"** → Starter + Tiingo + Marketaux + Reddit + Ollama.
- **"Pro data"** → Polygon/Massive paid or FMP paid as primary for full-universe intraday + estimates/transcripts.

### 4.3 Explicit non-goals
- No unofficial scraping (e.g. Yahoo) in core. If ever accepted, as a community plugin, disabled by default, with a ToS warning.
- No proxying or caching data for other users; LAN mode is for the owner's own devices.

## 5. Provider plugin layer (the heart of extensibility)

### 5.1 Capabilities (typed protocols in `cerno.plugin_sdk`)
```
reference.search, reference.profile, reference.universe, reference.identifiers
quotes.snapshot, quotes.stream
bars.daily, bars.intraday
fundamentals.statements, fundamentals.facts_asreported, fundamentals.shares
estimates.consensus, estimates.surprises
corporate.splits, corporate.dividends, calendar.earnings
ownership.insiders, ownership.institutions
news.headlines, news.stream, filings.list, filings.latest, filings.document, transcripts.get
social.mentions
macro.series
llm.chat, llm.embed
```
Each capability has a Pydantic request/response schema in `core/schemas`. Plugins return those models only.

### 5.2 Plugin contract
```python
class Provider(Protocol):
    id: str                      # "finnhub"
    display_name: str
    homepage: str; signup_url: str; terms_url: str
    requires_key: bool
    config_schema: type[BaseModel]       # key(s), plan tier, options
    capabilities: dict[str, CapabilitySpec]  # name -> {limits, coverage, latency, quality}
    async def healthcheck(self) -> Health  # used by wizard "Test" button
    # one method per capability, e.g.
    async def bars_daily(self, req: BarsRequest) -> list[Bar]: ...
```
- Discovery via Python entry points group `cerno.providers` → `pip install cerno-provider-eodhd` just works.
- `CapabilitySpec.limits`: e.g. `RateLimit(calls=60, per="minute")`, `daily_cap=250`, `max_ws_symbols=30`.

### 5.3 Capability router
- For each capability, an ordered **priority list** from settings (wizard picks smart defaults by quality: e.g. `bars.daily: [polygon, tiingo, fmp, finnhub, alphavantage, demo]`).
- Routes to the first configured & healthy provider with remaining budget; on error/429 → next provider (fallback) with circuit breaker.
- **Budget manager:** tracks per-provider calls (minute/day) in SQLite; the scheduler plans backfills inside budgets (e.g. FMP 250/day → prioritize watchlist & portfolio symbols, then by market cap).
- **Cache layer:** every response normalized and persisted; TTL by capability (quotes 1–5 s, daily bars until next close, fundamentals until next filing, profiles 7 d). Re-opening a ticker = zero calls.
- **Provenance:** every row stores `provider`, `fetched_at`; UI `FreshnessBadge` shows it.

### 5.4 Graceful degradation (feature ↔ capability matrix)
Each UI feature declares required and optional capabilities. The API returns `meta.missing_capabilities` and the UI renders a **`CapabilityGate`**:
- Required missing → compact empty state: "Earnings estimates need a provider with `estimates.consensus` (FMP, Finnhub). [Add key]".
- Optional missing → feature works, small note: "Intraday sentiment unavailable — add Reddit for social mentions".
- Real-time missing → falls back to latest snapshot polling (e.g. every 60 s within budget) with "Delayed" badge.

## 6. Data model (DuckDB + SQLite, abbreviated)

```sql
-- market.duckdb
issuer(id, name, cik, lei, country, sector, industry, description, website,
       sic, classified_by, profiled_at, profile_provider)   -- sector/industry = data/taxonomy ids
security(id, issuer_id, figi, ticker, exchange, type, active, listed_at, delisted_at,
         tracks)                                            -- ETFs: sector/industry followed
ticker_history(security_id, ticker, valid_from, valid_to)
index_member(index_id, security_id, valid_from, valid_to)   -- e.g. sp500, from data/universe
bar_1d(security_id, date, o,h,l,c,v, adj_close, provider)        -- also parquet-partitioned
bar_1m(security_id, ts, o,h,l,c,v, provider)                      -- rolling window (default 30 d)
fundamental_fact(issuer_id, concept, period_type, period_start, period_end, value, unit, filed_at, accession, form,
                 source_concept, provider)   -- concept = item id from data/fundamentals/xbrl_map.yaml
shares_outstanding(issuer_id, as_of, shares, filed_at, provider)
factor_score(issuer_id, date, factor, raw, z, pct_universe, pct_industry)
document(id, type, provider, url, title, body_path, published_at, ingested_at)
doc_entity(doc_id, issuer_id, confidence, sentiment, relevance)
event(id, doc_id, issuer_id, type, importance, ts, payload)
sentiment_daily(issuer_id, date, mean, wmean, n_docs, buzz_z, surprise_z)
relationship(id, src_id, dst_id, type, weight, weight_kind, confidence, method, source_dataset, valid_from, valid_to)
relationship_evidence(relationship_id, doc_ref, quote, url, extracted_by)
exposure_precomputed(center_id, node_id, tier, direction, exposure, best_path, as_of)
-- cerno.sqlite
setting, provider_config (keys encrypted with a local key in OS keychain or file), provider_budget,
watchlist, watchlist_item, screen, alert_rule, alert_event, portfolio, txn, note, job, job_run
```

Universe scope is configurable: default sync = watchlists + portfolio + S&P 500 + demo set; "full universe" is an opt-in job that plans itself inside provider budgets.

## 7. Real-time path
1. `quotes.stream` plugins (Finnhub WS, Alpaca WS, paid Polygon WS) subscribe to the **active interest set** = symbols subscribed on `/ws` (open views, first) ∪ watchlists ∪ portfolio, capped by `max_ws_symbols`; overflow symbols, or all of them without a stream, are polled with `quotes.snapshot` in batches of 100 at an interval keeping polling ≤ 25 % of every budget window (15 min when the market is closed). Three consecutive stream failures → poll for 5 min, then retry (`cerno.quotes.service`).
2. Ticks → last-state cache (MD-21; previous close from the quote or stored daily bars) + the current minute's bar built from ticks. The tick-built minute is live-only (charts); stored minutes come from providers' `bars.intraday` (P1-04b), since single-venue/last-trade feeds would make partial bars.
3. Browser has one WS to `/ws`; subscribes to channels (`q:AAPL`, `b1m:AAPL`, `events`, `jobs`) and gets the cached state on subscribe; the server publishes each symbol at most 10×/s (dirty set flushed every 100 ms). `GET /api/v1/quotes` seeds, `GET /api/v1/quotes/status` feeds the status bar.
4. Demo mode: replay engine emits simulated ticks from bundled intraday data (including SPY/QQQ/IWM for the index strip) so the UI always looks alive; demo is used only when no real provider offers quotes.
5. Market status & holidays (MD-24): NYSE calendar in code (`cerno.market.calendar`, Rule 7.2 observance, early closes, listed special closures); `GET /api/v1/market/status`; also decides when a daily bar is final.

### 7.1 Security search (P1-05)
`GET /api/v1/securities/search` ranks over an in-memory index (`cerno.search`) built from DuckDB `security` ⨝ `issuer` plus `ticker_history` (former tickers) and `data/universe/aliases.csv` (brand names). The index is rebuilt when a cheap aggregate over those tables changes (checked at most every 10 s); a query scans ~12k rows with a substring prefilter in 2–8 ms. Ranking: exact ticker → alias → exact core name (entity suffixes dropped) → ticker prefix / name prefix → all words prefix any order → substring (≥ 3 chars); ties: S&P 500 + core ETFs, other common/ETF, other types, delisted. Before the first universe sync it indexes the routed provider's `reference.universe` (cached 1 h; plus core ETFs unless that provider is demo), else falls back to `reference.search`. ⌘K seeds result prices with one `/quotes` batch (no WS subscriptions), streams only the highlighted row, and prefetches its daily bars after 150 ms.

## 8. Jobs (in-process scheduler; all times US/Eastern; user-adjustable)
| Job | Default schedule | Notes |
|---|---|---|
| `sync_universe` | daily 06:00 | SEC company tickers (free) + provider reference |
| `sync_bars_daily` | weekdays 17:30: tracked securities (watched, S&P 500, core ETFs) up to the last close, then history backfilled 5 years per call until the provider's first bar; on open, the missing range (≤ 2 years) in one call | raw bars + corporate actions; background keeps 20 % of daily/monthly budgets for interactive use |
| `sync_bars_intraday` | weekdays 16:20: watched symbols' 1-minute bars up to now, then 7-day chunks back to the window start (`CERNO_INTRADAY_DAYS`, default 30); minutes older than the window removed; on open, the minutes since the last stored one (≤ 5 days) in one call | raw minutes; demo replay is served live, never stored; same 20 % reserve |
| `sync_fundamentals` | daily 07:00 ET: tracked issuers (watched + S&P 500) older than 30 days or with a new report, 150/run; other issuers on first open | PIT |
| `watch_filings` | every 10 min: SEC latest-filings feed (`filings.latest`) → `issuer.report_at`; refreshes tracked issuers with a new 10-K/10-Q at once (20/run), others on next open; one recheck 2 h after the filing if SEC's XBRL lagged | no retries; history capped per job |
| `sync_news` | every 2–5 min for tracked issuers | dedupe, NLP enrich if `nlp` extra installed |
| `compute_factors` | after bars/fundamentals | universe = tracked + S&P 500 |
| `graph_refresh` | on start + weekly; extraction on new 10-K if LLM configured | merges bundled dataset with local extractions |
| `compute_exposures` | nightly 02:00 | |
| `alerts_eval` | streaming + after jobs | |
Jobs expose progress over WS; a **Jobs panel** shows status, last run, budget used.

## 9. Install & run modes

| Mode | Command | Who |
|---|---|---|
| Docker (recommended) | `git clone … && cd cerno && docker compose up` → opens `http://localhost:3000` | Everyone |
| Docker one-liner | `docker run -p 3000:3000 -v cerno:/data ghcr.io/<org>/cerno:latest` | Try it fast |
| Python | `uvx cerno up` or `pipx install "cerno[nlp]" && cerno up` | No Docker |
| Local LLM | `docker compose --profile llm up` (adds Ollama, pulls a default model on first use) | Copilot offline |
| Dev | `pnpm i && uv sync && ./cerno dev` (Vite HMR + uvicorn reload) | Contributors |

- `.env` is optional: keys can be set in `.env`, env vars, or the in-app wizard (stored encrypted in `cerno.sqlite`; encryption key in OS keychain via `keyring`, falling back to a file with 0600 perms).
- `cerno doctor` checks ports, Docker/Python versions, disk, provider health, rate budgets, and prints fixes.
- Binds `127.0.0.1`; `CERNO_HOST=0.0.0.0` requires `CERNO_PASSWORD`.

## 10. Security & privacy
- Keys never reach the browser; API returns masked keys only.
- No telemetry by default; opt-in anonymous ping documented in `docs/telemetry.md` with the exact payload.
- Dependency scanning (Dependabot, `pip-audit`, `pnpm audit`), CodeQL, signed images (cosign), SBOM per release.
- `SECURITY.md` with private vulnerability reporting enabled.

## 11. Performance practices
- Parquet + DuckDB for anything columnar (screener, factor history, backtests).
- Precompute nightly; serve from tables, not on-the-fly joins.
- SPA route-level code splitting; prefetch on `⌘K` highlight; charts and graph libraries lazy-loaded.
- NLP models loaded lazily and unloaded after idle.

## 12. Market replay & demo dataset
- `scripts/build_demo.py` builds `data/demo/` reproducibly: 50 tickers across all sectors (real tickers, **SEC public-domain fundamentals**, **synthetic prices** from a factor model + GBM with jumps calibrated to realistic vol/correlation, clearly labeled "Demo data"), 2 synthetic trading days of ticks for replay, ~300 hand-written sample news items, and the graph subset for those issuers.
- The demo set powers E2E tests, screenshots, the GIFs in the README, and the docs site — so visuals are reproducible.
