# Cerno — Phased Roadmap & Milestones (Open-Source)

> Assumes 1 maintainer full-time with Claude Code. Each phase ends at a **gate**; don't start the next until it passes. The order is chosen so that **a demo-able, installable app exists from Phase 1**, the public launch happens at the end of Phase 3 with the differentiators in place, and Phase 4 grows with the community.

## Overview

| Phase | Name | Duration | Outcome |
|---|---|---|---|
| 0 | Foundations | 2 weeks | Repo standards, CI, one-command run, plugin SDK, demo dataset v0, design system |
| 1 | Core Workstation | 5 weeks | Setup wizard, free providers, search, Equity Workspace, live quotes, watchlists |
| 2 | Intelligence Layer | 6 weeks | News + local sentiment, sectors & markets, factors, screener, alerts, graph v1 + open dataset |
| 3 | Differentiators & Launch prep | 5 weeks | Tier-2/3 graph + shock sim, portfolio & risk, backtester, Copilot (Ollama), docs site, GIFs, live demo |
| L | **Public launch** | 1 week | Show HN, Reddit, Product Hunt per `08-open-source-playbook.md §8` |
| 4 | Community growth | ongoing | Plugins, intl markets, options, server profile, mobile-friendly PWA |

```
Weeks:  1  2 | 3  4  5  6  7 | 8  9 10 11 12 13 | 14 15 16 17 18 | 19 | 20 →
        P0   |      P1       |        P2         |       P3       | L  | P4
                  ▲ repo can go public quietly here (early adopters)      ▲ launch
```

---

## Phase 0 — Foundations (W1–W2)
**Deliverables**
- Monorepo: `web/` (Vite + React + TS), `packages/ui`, `src/cerno` (Python, uv), `docs-site/`, `e2e/`.
- Repo standards from playbook §4: LICENSE(s), CONTRIBUTING, CoC, SECURITY, templates, CODEOWNERS, labels, Dependabot, devcontainer.
- CI (`ci.yml`): lint, typecheck, unit, build; release-please wired.
- FastAPI app serving the built SPA; `/ws` endpoint; settings via pydantic-settings + `.env.example`.
- Storage layer: SQLite (SQLAlchemy + Alembic) and DuckDB schema migrations; data dir handling.
- **Plugin SDK v0**: capability protocols, provider contract, router, rate limiter, budget manager, cache, contract test kit; plugins: `demo`, `sec_edgar`.
- **Demo dataset v0** builder (`scripts/build_demo.py`): 50 tickers, SEC fundamentals, synthetic prices, replay ticks.
- Dockerfile (multi-stage, multi-arch) + `compose.yaml`; `cerno` CLI: `up`, `dev`, `doctor`.
- Design tokens + 15 base components with Ladle stories; app shell, `⌘K`, status bar.

**Gate G0:** `git clone && docker compose up` on a clean Mac and Linux box opens a shell UI on demo data in < 3 min; CI green; contract kit passes for `demo` and `sec_edgar`.

## Phase 1 — Core Workstation (W3–W7)
**Deliverables**
- Provider plugins: `finnhub`, `alpaca`, `fmp`, `tiingo`, `polygon`, `fred`, `alphavantage` with fixtures.
- **First-run & Setup Wizard** (presets, Test buttons, bootstrap progress), Settings → Providers & Data Health, Jobs panel.
- Universe sync (SEC tickers), XBRL → standardized fundamentals with open concept map, PIT store.
- Bars: on-open fetch + budgeted backfill; real-time stream via Finnhub/Alpaca WS; demo replay; polling fallback.
- Search + `⌘K` with prefetch.
- Equity Workspace: header, Overview, Chart, Financials, Valuation (bands, reverse DCF, interactive DCF), Peers, Filings, Ownership (SEC Form 4/13F).
- Capability gates across all tabs.
- Watchlists (local), Home v0.

**Milestone M1 demo:** fresh clone → demo → paste free Finnhub + FMP keys → AAPL ticking live with 10 yrs financials and DCF.
**Gate G1:** 10 external testers install on their own machines; ≥ 90% succeed first try; workspace TTI < 1.5 s cached; PIT property tests pass. → **Repo can go public quietly** (no launch push yet) to start collecting early stars and feedback.

## Phase 2 — Intelligence Layer (W8–W13)
**Deliverables**
- News plugins (Finnhub, Alpaca/Benzinga, FMP, Marketaux, Tiingo), SEC 8-K watcher, IR RSS, Reddit.
- NLP tiers: lexicon (always), ONNX FinBERT + embeddings (`cerno[nlp]`), optional LLM enrichment; entity linking; events; stories; sentiment aggregates; feed UI; research notes (markdown files on disk).
- Factor engine + Factors tab + metric registry.
- Markets, Sectors (matrix, RRG), Breadth, Factor monitor, Macro (FRED).
- Screener + query language + presets; coverage indicator.
- Alerts engine + notifier plugins (desktop, SMTP, Discord/Slack, Telegram, ntfy).
- **Graph v1:** tier-1 ego graph, table, evidence inspector; **open dataset v1** for S&P 500 (maintainer-run extraction + review); dataset CI validation; `graph_edge` issue form.

**Milestone M2 demo:** Morning brief with sentiment-ranked stories; screener "quality + sentiment surprise"; NVDA tier-1 graph with SEC evidence — all on free keys.
**Gate G2:** sentiment F1 ≥ 0.80 (ONNX tier); dataset precision ≥ 85% on labeled sample; screener < 1 s; lite mode (no `nlp`) RAM ≤ 1.5 GB.

## Phase 3 — Differentiators & Launch Prep (W14–W18)
**Deliverables**
- Graph v2: tier-2/3, exposure precompute, Sankey, shock simulator, lead-lag, concentration flags, theme explorer, graph events in feed/alerts; `cerno graph extract` / `contribute`.
- Portfolio: CSV import presets, performance, allocation, factor exposure, risk model, VaR, hidden dependencies, scenarios, PDF export.
- Backtester + IC analysis; `cerno notebook` (opens Jupyter with a client preconfigured).
- Copilot: Ollama + Anthropic + OpenAI-compatible plugins, tools, RAG, citations, eval suite with per-model scores; compose `llm` profile.
- **Launch kit:** README per playbook, recorded GIFs pipeline, docs site, static live demo on Pages, PyPI + GHCR releases signed, install-matrix CI, 30+ good-first-issues, Discord, social preview.

**Gate G3 (launch readiness):** install-matrix green on 3 OSes for 2 weeks; beta install success ≥ 90%; README GIFs regenerate in CI; Copilot eval ≥ 90% on recommended cloud model and published scores for local models; zero P0 bugs open.

## Launch week (W19)
Execute `08-open-source-playbook.md §8`. Maintainer availability blocked for 3 days to answer HN/Reddit/issues.

## Phase 4 — Community growth (W20 →)
Prioritized by issues/upvotes; most items are designed for contributors:
1. More provider plugins (EODHD, Twelve Data intl, NSE/BSE India, LSE, TSX).
2. Options chains & implied move (plugin capabilities `options.*`).
3. Graph dataset to R1000, then R3000; customs-data plugin.
4. `server` profile (Postgres + multi-user auth) for small teams — optional.
5. PWA/mobile-friendly read views; push via ntfy.
6. Custom factor plugins & ML signal lab; Python SDK `cerno-client` on PyPI.
7. Crypto & ETF deep dives; i18n.

## Cross-cutting tracks
- **Design QA** weekly; Playwright visual regression on demo data.
- **Install reliability**: every install bug is P1; `cerno doctor` grows a check for each one.
- **Provider drift**: nightly live smoke tests (maintainer keys).
- **Docs**: same-PR docs updates; ADRs in `docs/adr/`.

## Key decisions log
| # | Decision | Due | Recommendation |
|---|---|---|---|
| D1 | License | Before going public (end P1) | AGPL-3.0 app + Apache-2.0 SDK + CC BY 4.0 data |
| D2 | Project/org name (GitHub, PyPI, npm, GHCR) | P0 | Check `cerno` availability; fallback `cerno-terminal` |
| D3 | Vector store: sqlite-vec vs LanceDB | P2 | sqlite-vec (fewer deps) |
| D4 | Default local LLM model to recommend | P3 | Pick by eval score at 8B size |
| D5 | Accept community scraping plugins? | P4 | No in core; allow external, unlisted |
| D6 | First non-US market | P4 | India (NSE/BSE) |
