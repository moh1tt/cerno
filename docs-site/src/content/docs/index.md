---
title: Cerno
description: Open-source, self-hosted investment research terminal.
---

**Cerno** is an open-source, self-hosted research terminal for investors: live quotes, charts, fundamentals, news & sentiment, sector analytics, factor scores, a supply-chain graph, factor backtester, and an optional AI Copilot.

## What you can do with Cerno

- **Research any stock**: live quotes, interactive charts, SEC fundamentals with YoY comparisons, insider and institutional ownership, news sentiment
- **Understand supply chains**: see which companies are customers/suppliers/competitors (tier 1/2/3), simulate a revenue shock and watch it propagate through the graph
- **Screen the market**: filter 8 000+ US stocks by any fundamental, technical, or factor metric using a simple expression language
- **Backtest factors**: measure IC, IC IR, and quantile portfolio performance for 22 built-in factors
- **Ask research questions**: the AI Copilot answers questions by calling Cerno's own APIs — every number is cited from live data

## Quick start

```bash
git clone https://github.com/moh1tt/cerno && cd cerno
docker compose up          # → http://localhost:3000  (demo data, no keys)
```

No keys needed to start. Add free API keys in **Settings › Providers** to unlock live data.

## Works with zero keys

The bundled demo dataset includes:
- 50 US equities with synthetic prices and real SEC fundamentals
- Supply-chain graph (S&P 500 coverage, CC BY 4.0)
- Sector reference data, factor scores, and screener data

## Documentation overview

| Section | Description |
|---------|-------------|
| [Install](install) | Docker, `uvx`, and dev setup |
| [Ticker page](ticker-page) | Overview of the equity workspace |
| [Supply-chain graph](graph) | Graph explorer, shock simulator, contributing edges |
| [Screener](screener) | Query language reference |
| [Factor backtester](backtester) | IC analysis and quantile portfolio methodology |
| [AI Copilot](copilot) | Ollama and cloud model setup |
| [Providers](providers/demo) | Per-provider setup guides |

> **Cerno is research software. Nothing it shows is investment advice.**
