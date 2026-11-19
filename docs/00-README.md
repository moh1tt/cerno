# Cerno — Planning Docs Index (v2, open-source & self-hosted)

Cerno is an open-source, self-hosted research terminal: `git clone`, bring your own (free) API keys, run one command, and a local web app opens with live quotes, charts, fundamentals, news, sentiment, sector analytics, factor scores and a tier-1/2/3 supply-chain graph.

| File | What it is |
|---|---|
| `01-master-prd.md` | Vision, personas (incl. contributors), modules, scope, journeys (first run!), adoption metrics, NFRs, licensing, risks |
| `feature-prds/M1-market-data.md` | Provider plugin layer, capability routing, budgets, free-first data, PIT fundamentals from SEC |
| `feature-prds/M2-equity-workspace.md` | The flagship single-ticker page (11 tabs), capability-gated |
| `feature-prds/M3-news-sentiment.md` | News/filings/social ingestion; lexicon → local ONNX FinBERT → optional LLM sentiment tiers |
| `feature-prds/M4-sectors-markets.md` | Heatmaps, sector rotation (RRG), breadth, factor monitor, macro |
| `feature-prds/M5-relationship-graph.md` | Supply-chain graph, tier 2/3 exposure, shock propagation, **open CC BY dataset** |
| `feature-prds/M6-screener-alerts.md` | Screener + query language, watchlists, local alerts & notifiers, backtests |
| `feature-prds/M7-portfolio-risk.md` | CSV portfolios, factor risk, hidden graph dependencies, scenarios |
| `feature-prds/M8-copilot.md` | Optional cited AI assistant: Ollama local or BYO cloud key |
| `03-architecture.md` | Single-process architecture, embedded storage (SQLite + DuckDB), free provider matrix, plugin contract, install modes |
| `04-design-system.md` | Design principles, tokens, components, key screens incl. setup wizard, provider status, demo mode |
| `05-quant-methodology.md` | Every factor, signal, risk, valuation and graph formula |
| `06-roadmap.md` | Phases 0–4 + launch week, gates, decisions log |
| `08-open-source-playbook.md` | README blueprint, license, repo standards, CI/CD, docs site, community, launch plan for GitHub Trending |
| `CLAUDE.md` | Drop at repo root: rules and commands for Claude Code |
| `07-build-prompts.md` | ~35 ordered prompts, one PR each |

**Start here:** create the repo, copy this folder to `docs/`, move `CLAUDE.md` to the root, then run `P0-01` from `07-build-prompts.md`.
