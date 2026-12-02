<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/cerno-logo-dark.png">
  <img alt="Cerno" src="assets/logo/cerno-logo-light.png" width="320">
</picture>

# Cerno

**English** · [Español](README.es.md)

**The open-source research terminal for investors.**

Live data · Deep fundamentals · News & sentiment · Supply-chain graph · Factor backtester · AI Copilot

[![CI](https://github.com/moh1tt/cerno/actions/workflows/ci.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/ci.yml)
[![Install matrix](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
[![License: Apache-2.0 (SDK)](https://img.shields.io/badge/SDK-Apache--2.0-blue)](LICENSES/Apache-2.0.txt)

<!-- HERO GIF: scripts/record_demo.ts → ⌘K → NVDA → live chart → factor scorecard → graph tier 2/3 → shock sim → Copilot chat -->
<!-- Replace with: <img src="docs/assets/demo.gif" alt="Cerno demo" width="800"> -->

</div>

---

## Quick start

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up          # → http://localhost:3000  (demo data, no keys needed)
```

```bash
# No Docker? With uv + Node 22:
./cerno up                 # Mac / Linux
.\cerno.ps1 up             # Windows (PowerShell)
```

```bash
# Local AI Copilot (Ollama):
docker compose --profile llm up
```

Your data lives in `./data/local` (Docker) or `~/.cerno`. Back it up by copying that folder.

---

## Features

<table>
<tr>
<td>

**Live markets**

Real-time quotes, bid/ask, volume, pre/post market. Stream via Finnhub, Alpaca, Polygon, or demo replay.

</td>
<td>

**Deep fundamentals**

Point-in-time SEC XBRL data — income, balance sheet, cash flow — with YoY change, common-size ratios, and a DCF model.

</td>
<td>

**News & sentiment**

Headlines from multiple providers scored locally on-device. No data leaves your machine.

</td>
</tr>
<tr>
<td>

**Sector rotation**

Relative-rotation graphs, heatmaps, breadth indicators, macro overlays.

</td>
<td>

**Supply-chain graph (tier 1/2/3)**

Customer/supplier/competitor relationships extracted from SEC 10-Ks. Shock simulator propagates a revenue drop through the graph.

</td>
<td>

**Screener & factor backtester**

Filter 8 000 + stocks by any metric. Measure factor IC, IC IR, and quantile portfolio CAGR / Sharpe with one click. `cerno notebook` launches Jupyter with a client pre-wired.

</td>
</tr>
<tr>
<td>

**AI Copilot** _(optional)_

Tool-calling research assistant grounded in Cerno's own data — every number is cited. Runs locally with Ollama (private) or via Anthropic / OpenAI-compatible cloud keys.

</td>
<td>

**Portfolio analytics**

Import a CSV of trades, track P&L, allocation, factor exposure, and hidden supply-chain dependencies.

</td>
<td>

**Alerts**

Rule-based alerts (price cross, factor threshold, news keyword) delivered via email, Slack, Telegram, or webhook.

</td>
</tr>
</table>

---

## Bring your own (free) keys

Cerno works with **zero keys** — demo data + SEC EDGAR gives you fundamentals, filings, and a supply-chain graph. Free keys from the providers below unlock live prices, news, and macro data. Every key is optional; add them in Settings › Providers or in `.env`.

| Provider                | What it unlocks                   | Free tier                   | Signup                                                              |
| ----------------------- | --------------------------------- | --------------------------- | ------------------------------------------------------------------- |
| Finnhub                 | Live quotes, bars, news           | 60 req/min                  | [finnhub.io](https://finnhub.io)                                    |
| Alpaca                  | Live + historical bars, streaming | Unlimited free              | [alpaca.markets](https://alpaca.markets)                            |
| Financial Modeling Prep | Fundamentals, bars                | 250 req/day                 | [financialmodelingprep.com](https://site.financialmodelingprep.com) |
| Tiingo                  | Bars, news                        | 50 req/hour                 | [tiingo.com](https://tiingo.com)                                    |
| Polygon.io              | Full-tick data                    | 5 req/min                   | [polygon.io](https://polygon.io)                                    |
| FRED                    | 800k macro series                 | Unlimited free              | [fred.stlouisfed.org](https://fred.stlouisfed.org)                  |
| Alpha Vantage           | Bars, fundamentals                | 25 req/day                  | [alphavantage.co](https://www.alphavantage.co)                      |
| Marketaux               | News                              | 100 req/day                 | [marketaux.com](https://www.marketaux.com)                          |
| **Ollama**              | Local AI Copilot                  | Free (runs on your GPU/CPU) | [ollama.com](https://ollama.com)                                    |
| Anthropic               | Cloud AI Copilot (Claude)         | Pay-as-you-go               | [anthropic.com](https://www.anthropic.com)                          |
| OpenAI-compatible       | Cloud AI Copilot                  | Varies                      | [openai.com](https://openai.com) or any compat endpoint             |

Copy `.env.example` → `.env` and fill in the keys you want:

```bash
cp .env.example .env
# edit .env, then restart
docker compose up
```

---

## How it works

One Python process (FastAPI + uvicorn) serves a React SPA, stores everything in one local folder (SQLite + DuckDB), and talks to data providers through plugins. The plugin SDK is Apache-2.0 so anyone can ship a provider without touching the core.

```
Browser (React 19, TanStack, Tailwind v4)
    ↕ REST + WebSocket (/ws)
FastAPI  →  Capability Router  →  Provider plugins
                 ↕                      ↕
            DuckDB (analytics)      Vendor APIs
            SQLite (settings, jobs)
```

Full architecture: [`docs/03-architecture.md`](docs/03-architecture.md) · [Docs site](https://moh1tt.github.io/cerno)

---

## Screenshots

<!-- 4–6 screenshots here once recorded. Use <picture> for dark/light. -->

_Screenshots coming soon — see the [docs site](https://moh1tt.github.io/cerno) for a live demo._

---

## Contributing

Cerno is designed to be extended. The most common contributions:

| Type                  | Effort    | Where to start                                                         |
| --------------------- | --------- | ---------------------------------------------------------------------- |
| New data provider     | ~30 lines | [`CONTRIBUTING.md`](CONTRIBUTING.md) → "Writing a provider"            |
| New factor / formula  | ~20 lines | `docs/05-quant-methodology.md`                                         |
| Graph edges (no code) | 5 min     | Use the [graph_edge issue form](.github/ISSUE_TEMPLATE/graph_edge.yml) |
| UI polish / chart     | Varies    | Good-first-issue list                                                  |

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide, including how to run the test suite and get a dev environment up in three commands.

---

## Community

- **[GitHub Discussions](https://github.com/moh1tt/cerno/discussions)** — Q&A, ideas, show & tell
- **[Discord](https://discord.gg/cerno)** — `#help`, `#dev`, `#data`, `#showcase`
- **[Good first issues](https://github.com/moh1tt/cerno/labels/good%20first%20issue)** — 30+ scoped tasks ready to pick up

---

## Roadmap

Phase 3 (current) is complete. Phase 4 adds plugins, international markets, options, and community-driven features. Track progress on the [GitHub Project board](https://github.com/moh1tt/cerno/projects) or in [`docs/06-roadmap.md`](docs/06-roadmap.md).

---

## License & disclaimer

| Component                            | License                               |
| ------------------------------------ | ------------------------------------- |
| Application (`web/`, `src/cerno/`)   | [AGPL-3.0-or-later](LICENSE)          |
| Plugin SDK (`src/cerno/plugin_sdk/`) | [Apache-2.0](LICENSES/Apache-2.0.txt) |
| Graph dataset (`data/graph/`)        | [CC BY 4.0](data/graph/LICENSE)       |

**Cerno is research software. Nothing it shows is investment advice.**
