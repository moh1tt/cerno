<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/cerno-logo-dark.png">
  <img alt="Cerno" src="assets/logo/cerno-logo-light.png" width="280">
</picture>

<h3>Open-source, self-hosted investment research terminal</h3>

<p>Live quotes · Deep fundamentals · News & sentiment · Supply-chain graph · Factor backtester · AI Copilot</p>

[![CI](https://github.com/moh1tt/cerno/actions/workflows/ci.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/ci.yml)
[![Install matrix](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml/badge.svg)](https://github.com/moh1tt/cerno/actions/workflows/install-matrix.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/moh1tt/cerno/badge)](https://scorecard.dev/viewer/?uri=github.com/moh1tt/cerno)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)
[![License: Apache-2.0 (SDK)](https://img.shields.io/badge/SDK-Apache--2.0-blue)](LICENSES/Apache-2.0.txt)

**[Live demo](https://cerno.fly.dev)** · **[Docs](https://moh1tt.github.io/cerno)** · **[Discord](https://discord.gg/8SVtaD3Ff)**

[English](README.md) · [Español](README.es.md)

</div>

---

<img src="docs/assets/cerno-hero.png" alt="Cerno — the research terminal you actually own" width="900">

---

## What is Cerno?

Cerno is a **self-hosted Bloomberg-alternative** you run with one command. It pulls live prices, SEC filings, news, and macro data from free-tier APIs, runs all analysis locally, and shows everything in a fast single-page terminal — dark and light themed. Your data never leaves your machine.

**[→ Try the hosted demo at cerno.fly.dev](https://cerno.fly.dev)** _(read-only, synthetic data — no API keys required)_

---

## Quick start

**Native install (recommended):**

Prerequisites: [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python) and Node 22+ with pnpm (`brew install node@22 && corepack enable` on macOS).

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
cp .env.example .env   # add API keys (all optional)
./cerno up             # Mac / Linux
.\cerno.ps1 up         # Windows (PowerShell)
```

Open **http://localhost:3000**. Demo data loads immediately — no API keys required.

**Docker (zero dependencies):**

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up
```

**With local AI Copilot (Ollama):**

```bash
docker compose --profile llm up
```

> Your data lives in `./data/local` (Docker) or `~/.cerno`. Back it up by copying that folder.

---

## Features

<table>
<tr>
<td width="33%">

### Live markets

Real-time quotes, bid/ask, volume, pre/post-market. Stream via Finnhub, Alpaca, Polygon, or demo replay.

</td>
<td width="33%">

### Deep fundamentals

Point-in-time SEC XBRL financials — income statement, balance sheet, cash flow — with YoY changes, common-size ratios, and a full DCF model.

</td>
<td width="33%">

### News & sentiment

Headlines from multiple providers scored on-device with a local NLP model. No text ever leaves your machine.

</td>
</tr>
<tr>
<td>

### Supply-chain graph

Customer / supplier / competitor relationships extracted from 10-K filings. Visualise tier-1, tier-2, and tier-3 exposure in a live graph. Shock-simulator propagates a revenue drop through the network.

</td>
<td>

### Screener & factor backtester

Filter 8 000+ stocks by any metric with a plain-text query. Measure factor IC, IC IR, and quantile portfolio CAGR / Sharpe in one click. `cerno notebook` launches Jupyter pre-wired to the local API.

</td>
<td>

### AI Copilot _(optional)_

Tool-calling research assistant grounded in Cerno's own data — every number is cited. Runs privately with Ollama or via Anthropic / OpenAI-compatible cloud keys.

</td>
</tr>
<tr>
<td>

### Sector analytics

Relative-rotation graphs, heatmaps, breadth indicators, macro overlays.

</td>
<td>

### Portfolio analytics

Import a CSV of trades, track P&L, allocation, factor exposure, and hidden supply-chain dependencies.

</td>
<td>

### Alerts

Rule-based alerts (price cross, factor threshold, news keyword) delivered via email, Slack, Telegram, Discord, or webhook.

</td>
</tr>
</table>

---

## Bring your own (free) keys

Cerno works with **zero keys** out of the box — demo data + SEC EDGAR gives you fundamentals, filings, and the full supply-chain graph. Free-tier keys from the providers below unlock live prices, news, and macro data. Every key is optional; add them in **Settings › Providers** or in `.env`.

| Provider                | What it unlocks                   | Free tier           | Signup                                                              |
| ----------------------- | --------------------------------- | ------------------- | ------------------------------------------------------------------- |
| Finnhub                 | Live quotes, bars, news           | 60 req/min          | [finnhub.io](https://finnhub.io)                                    |
| Alpaca                  | Live + historical bars, streaming | Unlimited           | [alpaca.markets](https://alpaca.markets)                            |
| Financial Modeling Prep | Fundamentals, bars                | 250 req/day         | [financialmodelingprep.com](https://site.financialmodelingprep.com) |
| Tiingo                  | Bars, news                        | 50 req/hour         | [tiingo.com](https://tiingo.com)                                    |
| Polygon.io              | Full-tick data                    | 5 req/min           | [polygon.io](https://polygon.io)                                    |
| FRED                    | 800 k macro series                | Unlimited           | [fred.stlouisfed.org](https://fred.stlouisfed.org)                  |
| Alpha Vantage           | Bars, quotes, fundamentals        | 25 req/day          | [alphavantage.co](https://www.alphavantage.co)                      |
| Marketaux               | News                              | 100 req/day         | [marketaux.com](https://www.marketaux.com)                          |
| **Ollama**              | Local AI Copilot                  | Free (your GPU/CPU) | [ollama.com](https://ollama.com)                                    |
| Anthropic               | Cloud AI Copilot (Claude)         | Pay-as-you-go       | [anthropic.com](https://www.anthropic.com)                          |
| OpenAI-compatible       | Cloud AI Copilot                  | Varies              | any compatible endpoint                                             |

```bash
cp .env.example .env
# Fill in the keys you want, then:
docker compose up
```

Run `uv run cerno doctor` at any time to see which providers are healthy and what each key unlocks.

---

## How it works

One Python process (FastAPI + uvicorn) serves the React SPA, keeps all data in a single local folder (SQLite + DuckDB), and routes every data request through a plugin capability layer. The plugin SDK is **Apache-2.0** so anyone can publish a data provider without touching the core.

```
Browser  (React 19, TanStack, Tailwind v4, Lightweight Charts)
    ↕  REST + WebSocket  /ws
FastAPI  ──→  Capability Router  ──→  Provider plugins  ──→  Vendor APIs
                     ↕                                             ↕
              DuckDB  (analytics, bars, factor scores)      SEC EDGAR (free)
              SQLite  (settings, jobs, portfolio, alerts)
```

- **Privacy by default** — binds to `127.0.0.1`; keys never sent to the browser or logged
- **Lightweight** — lite mode stays under 1.5 GB RAM; Docker image under 600 MB (no models)
- **Extensible** — provider plugins, formula registry, and a Jupyter client API

Full architecture: [`docs/03-architecture.md`](docs/03-architecture.md)

---

## Requirements

| Path    | Requirements                                                      |
| ------- | ----------------------------------------------------------------- |
| Docker  | Docker 24+ with Compose v2                                        |
| Native  | Python 3.12, Node 22, [uv](https://github.com/astral-sh/uv), pnpm |
| Windows | PowerShell 5.1 or 7, WSL2 optional                                |

Tested on Ubuntu 22/24, macOS 14+ (Apple Silicon + Intel), Windows 11.

---

## Contributing

Cerno is built to be extended. The most common first contributions take under an hour:

| Type                  | Effort    | Where to start                                                                   |
| --------------------- | --------- | -------------------------------------------------------------------------------- |
| New data provider     | ~30 lines | [CONTRIBUTING.md](CONTRIBUTING.md) → "Writing a provider"                        |
| New factor / formula  | ~20 lines | [`docs/05-quant-methodology.md`](docs/05-quant-methodology.md)                   |
| Graph edges (no code) | 5 min     | [graph_edge issue form](.github/ISSUE_TEMPLATE/graph_edge.yml)                   |
| UI polish / chart     | Varies    | [Good first issues](https://github.com/moh1tt/cerno/labels/good%20first%20issue) |
| Translation           | 1–2 hours | Copy `README.md` → `README.<lang>.md` and open a PR                              |

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide, including how to get a dev environment up in three commands and the definition of done for each change type.

```bash
./cerno dev      # Vite HMR on :5173 + uvicorn --reload on :8000
uv run pytest    # Python tests
pnpm test        # Vitest
pnpm e2e         # Playwright on demo data
```

---

## Community

- **[GitHub Discussions](https://github.com/moh1tt/cerno/discussions)** — Q&A, ideas, show & tell
- **[Discord](https://discord.gg/8SVtaD3Ff)** — `#help` · `#dev` · `#data` · `#showcase`
- **[Good first issues](https://github.com/moh1tt/cerno/labels/good%20first%20issue)** — 30+ scoped tasks ready to pick up

---

## Roadmap

Phase 3 (sector analytics, backtester, portfolio) is complete. Phase 4 adds plugins, international markets, options chains, and community-driven data providers. Track progress on the [GitHub Project board](https://github.com/moh1tt/cerno/projects) or in [`docs/06-roadmap.md`](docs/06-roadmap.md).

---

## License

| Component                            | License                               |
| ------------------------------------ | ------------------------------------- |
| Application (`web/`, `src/cerno/`)   | [AGPL-3.0-or-later](LICENSE)          |
| Plugin SDK (`src/cerno/plugin_sdk/`) | [Apache-2.0](LICENSES/Apache-2.0.txt) |
| Graph dataset (`data/graph/`)        | [CC BY 4.0](data/graph/LICENSE)       |

**Cerno is research software. Nothing it shows is investment advice.**
