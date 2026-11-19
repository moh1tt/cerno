# Cerno — Master Product Requirements Document

> *cerno* (Latin): "to sift, to discern, to decide."
> **Cerno is an open-source, self-hosted investment research workstation.** `git clone`, add your own API keys (free tiers work), run one command, and a local web app opens with live quotes, charts, fundamentals, news, sentiment, sector analytics, factor scores, and a supply-chain graph that maps every stock to its tier-1, tier-2 and tier-3 related tickers.

| Field | Value |
|---|---|
| Status | Draft v2.0 (open-source, self-hosted) |
| Owner | Mohit |
| Last updated | 2026-11-19 |
| Companion docs | `feature-prds/*`, `03-architecture.md`, `04-design-system.md`, `05-quant-methodology.md`, `06-roadmap.md`, `08-open-source-playbook.md`, `CLAUDE.md`, `07-build-prompts.md` |

---

## 1. Problem

Serious self-directed investors stitch together 6–10 tools: a broker chart, a news site, a screener, Reddit for sentiment, SEC EDGAR for filings, spreadsheets for factor work, and nothing at all for second-order relationships ("if TSMC guides down, who on my watchlist is exposed two hops away?").

Paid terminals (Bloomberg, FactSet, Koyfin) cost $500–25,000/yr and are closed. Open-source options are either **libraries** (yfinance, OpenBB Platform, zipline) that need you to write code, or **narrow apps** (Ghostfolio for portfolio tracking). Nothing open-source gives you a *beautiful, complete research UI* that runs on your laptop with free data.

**The gap:** a self-hosted, keyboard-first research terminal that combines live data, transparent quant analytics, NLP sentiment, and a navigable supply-chain graph — free, private (your data and keys never leave your machine), and hackable.

## 2. Vision

> "The research desk of a quant fund, on your laptop, in one command."

Principles:

1. **One command to wow.** `docker compose up` (or `npx cerno` / `uvx cerno`) → browser opens → it works **with zero keys** (bundled demo dataset). Adding a free key upgrades it to live data.
2. **Bring your own keys, free-first.** Every feature has a free-tier path. Paid providers are optional plugins that unlock more depth or speed.
3. **Graceful degradation.** Missing a provider? The feature shows what it can, labels what's missing, and links to the key that unlocks it. Nothing crashes, nothing is blank without explanation.
4. **Explainable quant.** Every score decomposes into its inputs. Click a number → formula, inputs, history, peer distribution.
5. **Connected context.** News, sentiment and earnings propagate through the relationship graph so users see second- and third-order effects.
6. **Local and private.** No telemetry by default, no accounts, local LLM option (Ollama). Your watchlists and notes are files you own.
7. **Hackable.** Provider plugins, factor plugins, and themes are small, documented, and testable — contributors can add a data source in an afternoon.

## 3. Target users (personas)

| Persona | Description | Jobs-to-be-done |
|---|---|---|
| **P1 — The Technical Retail Investor** ("Arjun", 29, SWE) | Holds 15–30 names, comfortable with Docker | Research a stock deeply before buying; get alerted when a thesis breaks; no subscription |
| **P2 — The Quant Hobbyist / Student** ("Lee", 23, MFE student) | Python-literate, wants factor data & backtests | Test signals on clean point-in-time data; extend with own factors; export to notebooks |
| **P3 — The Contributor** ("Dev", 35, OSS maintainer type) | Likes finance + good code | Add a provider plugin, a factor, a chart, or supply-chain edges; get a meaningful PR merged fast |
| **P4 — The Thematic Investor** | Invests by themes (AI capex, GLP-1, reshoring) | Find every listed beneficiary of a theme across tiers |
| **P5 — The Small Fund / RIA analyst** (secondary) | Self-hosts on a team server | Shared instance behind their VPN; paid data plugins |

**Primary for v1: P1, P2, P3.** P3 is critical: contributors make the project trend and sustain it.

## 4. Product pillars & modules

| # | Module | One-liner | Feature PRD |
|---|---|---|---|
| M1 | **Market Data Core & Provider Plugins** | Provider-agnostic data layer; free-first plugins; capability registry; local cache | `feature-prds/M1-market-data.md` |
| M2 | **Equity Workspace** | The single-ticker page: chart, fundamentals, valuation, factor scorecard, estimates, ownership, filings | `feature-prds/M2-equity-workspace.md` |
| M3 | **Research, News & Sentiment** | News + filings + transcripts + social, entity-tagged, sentiment-scored locally, event-detected | `feature-prds/M3-news-sentiment.md` |
| M4 | **Sectors & Markets** | Sector/industry heatmaps, rotation, breadth, macro dashboard, factor returns | `feature-prds/M4-sectors-markets.md` |
| M5 | **Relationship Graph** | Supplier/customer/competitor graph with tier-2/3 traversal, exposure %, shock propagation; **ships with an open, community-curated dataset** | `feature-prds/M5-relationship-graph.md` |
| M6 | **Screener, Watchlists & Alerts** | Factor/fundamental/technical screener, watchlists, local alerts, backtests | `feature-prds/M6-screener-alerts.md` |
| M7 | **Portfolio & Risk** | CSV import, P&L, factor exposure, graph-propagated risk, scenario shocks | `feature-prds/M7-portfolio-risk.md` |
| M8 | **Copilot (optional)** | LLM grounded on local data, always cited — Ollama local or BYO cloud key | `feature-prds/M8-copilot.md` |
| X | **Platform** | One-command install, setup wizard, provider status, settings, command palette, plugins, CLI | `03-architecture.md`, `04-design-system.md` |

## 5. Scope

### 5.1 In scope for v1.0
- US equities + ETFs (~8,000 common + ~3,000 ETFs) as the default market; data layer designed for other markets via plugins.
- **Zero-key demo mode:** bundled dataset (~50 tickers, SEC fundamentals, synthetic-but-realistic prices, sample news, prebuilt graph) so the app is fully explorable before any signup.
- **Free-tier live mode:** with free keys (Finnhub, Alpaca, FMP, Tiingo, FRED, SEC EDGAR — see architecture §4), the user gets real-time or near-real-time quotes for a watchlist, daily history, fundamentals, news, macro.
- Fundamentals with point-in-time storage; SEC EDGAR filings and XBRL facts (free, no key).
- News + filings + transcripts (provider-dependent) with **local** FinBERT-class sentiment on CPU.
- Relationship graph: bundled open dataset for the S&P 500 + local extraction pipeline the user can run with their LLM of choice.
- Factor scorecard (Value, Quality, Momentum, Growth, Low-Vol, Size, Sentiment, Revisions).
- Screener, watchlists, alerts (desktop notifications, optional SMTP / Telegram / Discord webhook).
- Portfolio via CSV import; factor & graph exposure; scenario shocks.
- Optional Copilot via Ollama (local) or BYO Anthropic/OpenAI key.
- Install paths: Docker Compose (primary), `uvx cerno` / `pipx` single-process "lite" mode, and dev setup.
- Runs on macOS (Apple Silicon + Intel), Linux, Windows (WSL2 + Docker Desktop). Minimum: 4 GB RAM free, 5 GB disk (lite), 8 GB RAM (full with local NLP).

### 5.2 Explicitly out of scope for v1
- Hosted SaaS, user accounts, billing, multi-tenancy. (A single optional local password protects LAN-exposed instances.)
- Order execution / brokerage. Research only.
- Redistributing vendor data. Cerno never ships or proxies third-party market data; each user fetches with their own keys under their own provider terms. The bundled demo set contains only public-domain (SEC) or synthetic data.
- Options, futures, FX, crypto (v2 plugins), native mobile apps.
- Personalized investment advice.

## 6. Key user journeys

**J0 — First run (all personas) — the "trend on GitHub" moment**
1. `git clone https://github.com/<org>/cerno && cd cerno && docker compose up` (or `./cerno up`).
2. Browser opens `http://localhost:3000` in < 3 min on a fresh machine (images prebuilt on GHCR; no local build).
3. App runs in **Demo mode** with a banner: "Exploring demo data. Add a free key to go live →".
4. Setup wizard: pick providers (free ones highlighted, "Get a free key ↗" links, paste key, **Test** button shows ✓ and rate limit). Keys stored in local `.env` / encrypted local settings.
5. Data bootstraps in background with a visible progress panel (universe → watchlist prices → fundamentals → news). Usable within 60 s of adding keys.

**J1 — "Should I buy this?" (P1)**
`⌘K` → "AVGO" → workspace in < 1 s: live price, "What's moving it", factor scorecard (hover for formulas), valuation bands + reverse DCF, graph tab (customers AAPL/GOOGL/META, tier-2 hyperscaler capex exposure), news clustered with sentiment trend → add to watchlist, alert "notify if Revisions percentile < 50 or a tier-1 customer has a negative earnings event."

**J2 — Morning brief (P1)**
Home: watchlist/portfolio P&L, overnight movers, top events affecting holdings **including tier-2/3 exposure**, sector heatmap, macro strip → click "TSMC guidance cut — 7 of your names exposed" → graph with propagation paths.

**J3 — Picks-and-shovels (P4)**
Theme "AI datacenter power" → seeds (VRT, ETN, CEG) → expand tier-2 suppliers → filter mkt cap > $2B and Quality > 60th pct → save as screen + watchlist.

**J4 — Test a signal (P2)**
Screener → "Low-vol + positive revisions" → Backtest → IC, turnover, drawdown → export parquet / open in Jupyter via `cerno notebook`.

**J5 — Contribute a provider (P3)**
`cerno plugin new provider --name eodhd` → scaffold with interface, fixtures, contract tests → implement 3 methods → `pnpm test:plugin eodhd` passes → PR with checklist → merged within a week.

## 7. Success metrics (open-source adoption)

| Category | Metric | Target (6 months after public launch) |
|---|---|---|
| Discovery | GitHub stars | 5,000 (stretch 15k); appear in GitHub Trending (Python or TypeScript) in launch week |
| Activation | Clone → app running (opt-in anonymous ping or survey) | ≥ 70% succeed first try; median time-to-UI < 5 min |
| Activation | Demo → live mode (added ≥1 key) | ≥ 50% of active installs |
| Retention | Users returning weekly (opt-in) | ≥ 35% |
| Community | External contributors with merged PRs | ≥ 50 |
| Community | Provider plugins (incl. community) | ≥ 12 |
| Community | Graph dataset edges contributed via PR | ≥ 5,000 reviewed edges |
| Health | Median time to first response on issues | < 48 h |
| Health | CI green on `main` | ≥ 98% of days |
| Performance | Ticker workspace TTI on a 2020 laptop | < 1.5 s (P95, cached) |
| Quality | Copilot answers with ≥1 valid citation | 100% |

Telemetry: **off by default**. A one-time opt-in prompt offers anonymous counts (version, OS, which providers are configured — never keys or tickers).

## 8. Non-functional requirements

- **Install:** one command; prebuilt multi-arch images (linux/amd64, linux/arm64); first run < 3 min on 100 Mbps; no compiling native deps on the user machine.
- **Footprint:** "lite" profile ≤ 1.5 GB RAM idle (SQLite/DuckDB, no Redis, no NLP model loaded until needed); "full" profile ≤ 4 GB RAM.
- **Rate-limit respect:** every provider plugin declares limits; a central scheduler never exceeds them; caching means re-opening a ticker never re-fetches unchanged data.
- **Offline:** cached data is viewable offline; demo mode works fully offline.
- **Performance:** cached API reads P95 < 100 ms; charts render 10k candles at 60 fps; screener over cached universe < 1 s.
- **Data correctness:** point-in-time fundamentals; survivorship-aware where provider data allows (documented per provider).
- **Security:** binds to `127.0.0.1` by default; LAN mode requires setting a password; keys never sent to the browser; keys never logged.
- **Accessibility:** WCAG 2.2 AA; color-blind safe up/down encoding.
- **Portability:** user data in one directory (`~/.cerno` or the `./data` volume): DB, parquet cache, settings, notes — easy backup and migration.
- **Code quality:** typed end to end, ≥ 80% coverage on `cerno_quant`, contract tests for every plugin, reproducible builds, signed releases.

## 9. Licensing & legal guardrails

- **Project license:** recommendation is **AGPL-3.0** for the app (protects against closed SaaS forks; precedent: OpenBB, Ghostfolio, Plausible all grew large under AGPL) with **Apache-2.0** for the plugin SDK and the graph dataset under **CC BY 4.0** (Open Data). Alternative if maximum corporate adoption matters more than fork protection: Apache-2.0 for everything. Decision D1 in the roadmap.
- **Data:** Cerno is software only. Users agree to each provider's terms when they create a key; the setup wizard links to them. Free tiers are generally licensed for personal, non-commercial use — documented in `docs/providers.md`. No unofficial scraping plugins are shipped in core (e.g. yfinance-style scraping lives, if at all, in a clearly labeled community plugin with a ToS warning, disabled by default).
- **Demo dataset:** SEC EDGAR data (US public domain), synthetic prices generated from calibrated models and labeled "demo", hand-written sample news. No vendor data.
- **Disclaimers:** "Not investment advice" in the footer and README; descriptive scores only ("Quality: 92nd percentile"), no Buy/Sell ratings.
- **Third-party licenses:** TradingView Lightweight Charts (Apache-2.0, requires attribution link), FinBERT model weights, fonts — tracked in `THIRD_PARTY_NOTICES.md`, checked in CI.

## 10. Risks & mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Free-tier limits make the app feel slow/empty | High | Watchlist-first fetching, aggressive local cache, background backfill with progress, demo data fallback, clear "unlock more with X" hints |
| Install friction kills adoption | High | Prebuilt images, `cerno doctor` diagnostics, tested on 3 OSes in CI, lite mode without Docker |
| Providers change APIs/limits | Medium | Plugin isolation, recorded fixtures, nightly live smoke tests (maintainer keys, not in public CI), community maintainers per plugin |
| Relationship data is sparse | High | Bundled open dataset seeded from SEC 10-K disclosures; local LLM extraction; contribution workflow with evidence requirement |
| Maintainer burnout | High | Good-first-issues, CODEOWNERS per area, triage bots, clear scope (`docs/non-goals.md`) |
| Legal concerns over data | Medium | No data redistribution; ToS links; no scraping in core |
| Heavy ML deps bloat install | Medium | NLP in an optional `nlp` profile/extra; ONNX-quantized FinBERT (~110 MB) instead of full PyTorch where possible |

## 11. Open questions
1. License: AGPL-3.0 (recommended) vs Apache-2.0.
2. Project/org name availability on GitHub, PyPI, npm and GHCR ("cerno" may be taken — check `cerno-terminal`, `cernohq`).
3. First non-US market plugin (India NSE/BSE has a big open-source finance audience).
4. Whether to accept community scraping plugins at all.

## 12. Glossary
- **Provider plugin:** an adapter implementing one or more data capabilities (quotes, bars, fundamentals, news…).
- **Capability:** a typed data function (`quotes.realtime`, `bars.daily`, `fundamentals.statements`, `news.headlines`, …) that features depend on.
- **Demo mode:** running only on the bundled dataset.
- **Tier-1 relationship:** direct, disclosed or strongly evidenced link (A supplies B). **Tier-2/3:** 2 or 3 hops along supplier/customer edges.
- **Exposure weight:** fraction of revenue (customer edge) or COGS (supplier edge) attributable to a counterparty.
- **Point-in-time (PIT):** data as known on a date, without later restatements.
- **IC:** information coefficient — rank correlation between a signal and forward returns.
