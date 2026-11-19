# Cerno — Ordered Claude Code Build Prompts (Open-Source edition)

How to use:
1. Create an empty GitHub repo (private until Gate G1), copy this folder into `docs/`, move `docs/CLAUDE.md` to the repo root.
2. Run prompts **in order**, one per Claude Code session (or `/clear` between). Each is sized for one PR (~≤ 800 changed lines; ask Claude to split if bigger).
3. Start each in plan mode (`shift+tab`), approve the plan, then let it implement.
4. Respect the gates in `docs/06-roadmap.md`.

Every prompt implicitly includes:
> "Read CLAUDE.md and the referenced docs first. Plan before coding. Implement with tests; run lint/typecheck/tests; verify demo mode still works; summarize changes and any deviation from the PRD."

---

## Phase 0 — Foundations

**P0-01 Monorepo & repo standards**
> Scaffold the repo layout from `docs/03-architecture.md §3`: `web/` (Vite + React 19 + TS strict + TanStack Router), `packages/ui`, Python package `src/cerno` managed by uv (Python 3.12, extras `nlp`, `llm`, `dev`), `docs-site/` (Astro Starlight placeholder), `e2e/`. Add every file from `docs/08-open-source-playbook.md §4`: LICENSE files per decision D1 (AGPL-3.0 app, Apache-2.0 for `src/cerno/plugin_sdk` and `plugins-template/`, CC BY 4.0 for `data/graph/`), CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, GOVERNANCE, SUPPORT, issue forms (bug, feature, provider request, graph edge, config.yml), PR template, CODEOWNERS, dependabot, labels file, .editorconfig, devcontainer. Add a placeholder README following the §2 blueprint.

**P0-02 CI**
> Create `.github/workflows/ci.yml` (lint, typecheck, unit tests both languages with caching, SPA build, size-limit), `codeql.yml`, `scorecard.yml`, and release-please config. Add pre-commit with ruff, prettier, eslint, and SPDX header check (`reuse lint`).

**P0-03 App skeleton & storage**
> Build the FastAPI app in `src/cerno/app`: settings via pydantic-settings (all keys optional, `.env.example` fully commented with signup links), data dir resolution (`CERNO_DATA_DIR`, default `~/.cerno`), SQLite via SQLAlchemy + Alembic, DuckDB connection manager with schema migrations for tables in `03-architecture.md §6`, `/api/v1/health`, `/ws` with channel subscribe/unsubscribe, static serving of the built SPA with SPA fallback, bind 127.0.0.1 unless `CERNO_HOST` + `CERNO_PASSWORD`. Typer CLI with `cerno up` (starts server, opens browser), `cerno dev`, `cerno doctor` (stub checks). Generate TS client via `pnpm gen:api`.

**P0-04 Plugin SDK, router, budgets, cache**
> Implement `src/cerno/plugin_sdk` (capability protocols and Pydantic schemas from `03-architecture.md §5.1`, `Provider` contract, `CapabilitySpec`, `RateLimit`), entry-point discovery (`cerno.providers`), capability router with priority lists, fallback, circuit breaker, budget manager persisted in SQLite, response cache with per-capability TTLs, provenance meta, and `meta.missing_capabilities`. Build a reusable **contract test kit** (`cerno.plugin_sdk.testing`) that any plugin can run with vcrpy fixtures. Requirements MD-1…MD-8.

**P0-05 Demo & SEC EDGAR plugins + demo dataset**
> Implement `scripts/build_demo.py` (deterministic, seeded): 50 tickers across 11 sectors with SEC XBRL fundamentals (fetched once by the script, committed as parquet), synthetic daily prices from a sector-factor model + GBM with jumps calibrated to realistic vol/correlation, 2 days of synthetic intraday ticks, ~300 handwritten sample news items with entities/sentiment, synthetic estimates, and a demo graph subset. Implement the `demo` plugin (all capabilities, replay engine emitting time-shifted ticks) and `sec_edgar` plugin (company tickers universe, submissions, company facts, filings list/document, Form 4, 13F; 10 req/s; User-Agent from settings). Both pass the contract kit.

**P0-06 Docker & one-command run**
> Multi-stage `Dockerfile` (pnpm build web → copy into slim Python image with uv; non-root; healthcheck; ≤ 600 MB) and `compose.yaml` (service `cerno` on :3000 with `./data` volume, `restart: unless-stopped`; profile `llm` adding Ollama). POSIX `./cerno` launcher and `cerno.ps1`. Add `install-matrix.yml` workflow that runs `docker compose up` and `uvx`-style install smoke tests on ubuntu, macOS arm64 and Windows, asserting the UI responds on demo data.

**P0-07 Design tokens, UI kit, app shell**
> Implement `packages/ui` per `docs/04-design-system.md §2–3` (all tokens dark/light, typography, density, motion; components incl. PriceTicker, DeltaBadge, Sparkline, StatGrid, PercentileBar, FreshnessBadge, ConfidencePill, CapabilityGate, ProviderBadge, StatusBar, DataTable base, Skeleton) with Ladle stories. Build the app shell (§4): sidebar, top bar, `⌘K` palette, `⌘J` drawer placeholder, `g`-chords, `?` sheet, status bar, demo banner, route skeletons for all sections.

✅ Gate G0.

## Phase 1 — Core Workstation

**P1-01 Free provider plugins**
> Implement plugins `finnhub`, `alpaca`, `fmp`, `tiingo`, `polygon`, `fred`, `alphavantage` per the matrix in `03-architecture.md §4.1`: declare capabilities and free-tier limits, healthcheck with plan detection where possible, normalization to core schemas, WS streams for Finnhub/Alpaca. Record fixtures; all pass the contract kit. Write one docs-site page per provider ("Get a free key" with steps).

**P1-02 Setup wizard & Settings**
> Build first-run and the Setup Wizard per `04-design-system.md §5.9` (presets, per-provider rows with Get key/Test, starter lists, bootstrap progress over the `jobs` WS channel), Settings → Providers (status, budgets, capability routing drag-order) and Data Health + Jobs panel (§5.10). Keys stored encrypted (keyring, file fallback 0600); env-managed keys shown read-only. API from M1 §4.

**P1-03 Universe, fundamentals, jobs**
> In-process scheduler (APScheduler + persistent job table, progress events). Jobs: `sync_universe` (SEC tickers + provider reference, FIGI mapping, SIC→open taxonomy in `data/taxonomy/`), `sync_fundamentals` (XBRL → standardized via `data/xbrl_map.yaml`, PIT, optional FMP overlay with provenance), EDGAR filing watcher for tracked issuers. Hypothesis PIT tests. MD-10…MD-14, MD-40…MD-44.

**P1-04 Bars & real-time**
> On-open daily-bar fetch with budgeted background backfill to parquet; intraday rolling window; adjustments; DuckDB aggregations. Real-time: interest-set manager, WS stream plugins, overflow polling, last-state cache, 1m bar builder, `/ws` coalescing; frontend singleton WS + Zustand store + `useQuote`/`useBars`; badges per MD-23. Test the budget planner with a fake clock (MD-5 acceptance).

**P1-05 Search & ⌘K**
> `/api/v1/securities/search` (DuckDB/SQLite FTS + exact ticker boost + aliases) < 50 ms; `⌘K` with recents, logos (monogram fallback), live mini price, prefetch on highlight.

**P1-06 Equity Workspace: header, Overview, Chart**
> `/t/$symbol` per M2 §2, §3.1, §3.2 with Lightweight Charts v5 (indicators, compare, synced crosshair, live last bar, event markers), Cerno Snapshot deterministic insights, right rail. Capability gates and ETF/delisted variants.

**P1-07 Financials, Valuation, Peers, Filings, Ownership**
> M2 §3.3, §3.4 (DCF in `cerno.quant` + TS mirror tested against Python fixtures, 30+ fps sliders, assumptions saved locally), §3.9 from SEC Form 4/13F, §3.10 filings reader, §3.11 peers. All SEC-based tabs must work with zero keys on any US ticker.

**P1-08 Watchlists & Home v0**
> Local watchlists (WL-1/2/4) with live virtualized table and configurable columns; Home v0 (index strip, movers in watchlists, upcoming earnings). Starter lists from the wizard.

✅ Gate G1 → repo may go public quietly; set decision D1 (license) before.

## Phase 2 — Intelligence Layer

**P2-01 News, filings, social ingestion**
> News plugins (Finnhub, Alpaca news, FMP, Marketaux, Tiingo), IR RSS (`data/rss_feeds.yaml`), Reddit plugin (OAuth, non-commercial), SEC 8-K classification. Normalize to `document`, dedupe (SimHash), store bodies compressed in `docs/`. M3 §2–3.

**P2-02 NLP tiers**
> `cerno.nlp`: lexicon sentiment + rule events (always on); `cerno[nlp]` tier with quantized ONNX FinBERT and bge-small embeddings (lazy download to `models/` with checksums, lazy load/unload) and sqlite-vec; optional LLM enrichment via `llm.py` with JSON schema and daily budget. Entity linking (NS-1), entity-level sentiment (NS-2), events (NS-3), importance (NS-5). Eval harness and F1 report. Include the script that exports and quantizes FinBERT to ONNX.

**P2-03 Stories, sentiment, feeds, notes**
> NS-4, NS-6, NS-7, feeds UI with StoryCard and live insertion, News & Sentiment tab, research notes stored as markdown files in the data dir with frontmatter (tickers, tags) and full-text search.

**P2-04 Factor engine & Factors tab**
> All factors and Cerno Score per `05-quant-methodology.md §1–2` with metric registry; jobs `compute_factors`, `factor_returns`; Factors tab EQ-40…EQ-43 with registry tooltips and local reweighting presets.

**P2-05 Markets & Sectors**
> M4 screens: treemap (ECharts canvas), movers, catalysts, sector matrix, RRG with tails, industry drilldown, breadth, factor monitor, macro (FRED). Budget-aware backfill of S&P 500 + sector ETFs with progress.

**P2-06 Screener**
> M6 SC-1…SC-6: wide parquet screen table, DuckDB query service, query language parser ↔ chip builder round-trip, universes, presets, saved screens, coverage indicator.

**P2-07 Alerts & notifiers**
> AL-1…AL-6 on the in-process bus; notifier plugins (browser/desktop, SMTP, Discord/Slack webhook, Telegram, ntfy); `cerno service install` (launchd/systemd).

**P2-08 Graph v1 + open dataset**
> M5 tier-1: DuckDB graph tables, rustworkx traversal, dataset loader for `data/graph/*.jsonl` with JSON Schema, confidence fusion; maintainer extraction pipeline (XBRL concentration facts + LLM triple extraction from 10-Ks with evidence quotes, entity resolution, review CLI `cerno graph review`) to produce dataset v1 for the S&P 500; `graph-data.yml` CI validation with bot diff comment. UI: ego graph (Sigma.js radial tiers), table, evidence inspector.

✅ Gate G2.

## Phase 3 — Differentiators & Launch Prep

**P3-01 Graph tier-2/3, exposures, Sankey, timeline** — `05-quant-methodology.md §6.1–6.2`, RG-1…RG-3, RG-10; nightly `compute_exposures`.

**P3-02 Shock simulator, lead-lag, flags, themes** — §6.3–6.5, RG-5…RG-9, RG-11; calibration notebook in `docs/research/propagation.md`; graph events into feeds/alerts.

**P3-03 Local extraction & contribution flow** — `cerno graph extract --tickers` (Ollama or cloud key) and `cerno graph contribute` (writes JSONL diff + opens a PR via `gh` if available, else prints instructions); UI local edge edits with export.

**P3-04 Portfolio & risk** — M7 PF-1…PF-10 with broker CSV presets (`data/import_presets/`), risk model per `05-quant-methodology.md §4`, scenarios, local PDF export.

**P3-05 Backtester & notebook** — SC-7 + `05-quant-methodology.md §3`; `cerno notebook` launching Jupyter with a preconfigured Python client; validation vs independent pandas implementation.

**P3-06 Copilot** — M8 with Ollama, Anthropic and OpenAI-compatible plugins, tool calling over internal APIs, hybrid RAG (FTS + sqlite-vec), citation contract + numeric post-check, `⌘J` drawer with Local/Cloud indicator, 150-question eval suite and a script publishing per-model scores to docs.

**P3-07 Docs site & static live demo** — Starlight site per playbook §6 (install, providers, guides, methodology generated from the metric registry, plugin SDK reference, CLI/config/API reference with Scalar); static read-only demo build (SPA + exported demo JSON) deployed to GitHub Pages via `docs.yml`.

**P3-08 README, GIFs, release pipeline** — Final README per playbook §2; `scripts/record_demo.ts` Playwright flows → mp4/gif/webp; social preview image; `release.yml` (multi-arch GHCR image signed with cosign + SBOM, PyPI trusted publishing, release notes, GIF regeneration). Seed 30+ good-first-issues from a `scripts/seed_issues.yaml` via `gh`.

✅ Gate G3 → Launch week per playbook §8.

## Phase 4 — Community growth
Turn each roadmap item into an issue with acceptance criteria and a "how to" note so contributors (and Claude Code sessions) can pick them up independently. Suggested first prompts: `P4-01 NSE/BSE India provider plugin`, `P4-02 options capability + plugin`, `P4-03 graph dataset R1000 extraction batch`, `P4-04 server profile with Postgres + auth`.

---

## Tips
- Start each session with the prompt id ("Do P1-04") so Claude reads the right PRD sections.
- For UI prompts, ask for Playwright screenshots at 1440/1024/390 in both themes on demo data, compared against `04-design-system.md`.
- When a provider response surprises you, fix the plugin and its fixture, never downstream code.
- After each phase, re-run the install-matrix workflow and a fresh-clone test on your own machine.
