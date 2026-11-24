<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/cerno-logo-dark.png">
  <img alt="Cerno" src="assets/logo/cerno-logo-light.png" width="320">
</picture>

# Cerno

**The open-source research terminal for investors.**

Live data, fundamentals, sentiment, and a supply-chain graph. Self-hosted. Bring your own free API keys.

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
<!-- Badges to add as they go live: CI · release · Docker pulls · PyPI · Scorecard · Discord · stars -->

<!-- HERO GIF (12–15 s): ⌘K → NVDA → live chart → factor scorecard → graph tier 2/3 → shock sim. Recorded by scripts/record_demo.ts (P3-08). -->

</div>

> **Status: early development (Phase 0).** Cerno installs and runs on demo data, but the UI is still a placeholder. Follow progress in [`docs/06-roadmap.md`](docs/06-roadmap.md).

## Quick start

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up        # → http://localhost:3000 — demo data, no keys needed
# no Docker? with uv + Node 22:  ./cerno up   (Windows: .\cerno.ps1 up)
```

Your data lives in `./data/local` (Docker) or `~/.cerno`; back up by copying that folder.
`docker compose --profile llm up` adds a local Ollama for the Copilot.

## Features

|                                                |                                                                |                                                       |
| ---------------------------------------------- | -------------------------------------------------------------- | ----------------------------------------------------- |
| **Live markets** — real-time quotes and charts | **Deep fundamentals** — point-in-time SEC data, DCF            | **News & sentiment** — scored locally on your CPU     |
| **Sector rotation** — heatmaps, RRG, breadth   | **Supply-chain graph** — tier 1/2/3 exposure with SEC evidence | **Screener & backtests** — factor queries, IC, alerts |

## Bring your own (free) keys

Cerno works with **zero keys** (demo data + SEC EDGAR). Free keys from providers such as Finnhub, Alpaca, FMP, Tiingo and FRED unlock live data. Every key is optional; see `.env.example` (coming in P0-03).

## How it works

One Python process (FastAPI) serves a React SPA, stores everything in one local folder (SQLite + DuckDB + Parquet), and talks to data providers through plugins. Details: [`docs/03-architecture.md`](docs/03-architecture.md).

## Contributing

Providers, factors, charts and graph edges are all welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## License & disclaimer

App: [AGPL-3.0-or-later](LICENSE). Plugin SDK and plugin template: [Apache-2.0](LICENSES/Apache-2.0.txt). Graph dataset: [CC BY 4.0](data/graph/LICENSE).

**Cerno is research software. Nothing it shows is investment advice.**
