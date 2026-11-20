---
title: Demo data
description: The bundled, offline dataset that powers Cerno with zero keys.
---

**Key:** none · **Network:** none · **Always on**

Cerno ships with a demo dataset so every screen works the moment you start it.
It covers 50 well-known US-listed companies across all 11 sectors.

| Real (SEC public domain) | Simulated |
|---|---|
| Company profiles, XBRL fundamentals, shares outstanding, filings list | Daily prices (~5 years), live ticks, intraday bars, analyst estimates |
| Supply-chain graph: 37 relations, each quoting a 10-K/20-F | ~300 sample headlines (fictional, labelled "Demo Wire") |

Simulated prices come from a sector-factor model, so stocks in the same sector move
together and volatilities look realistic, but **they are not market data**. Demo
quotes are labelled `DEMO` and the app shows a demo banner.

Any real provider you configure takes priority over demo data automatically.

## Live replay

Quotes and intraday bars come from a two-session loop of one-minute bars that runs on
your clock, so charts tick even on weekends. The loop starts and ends at the last
daily close, so it never jumps.

## Rebuilding

```bash
uv run python scripts/build_demo.py
```

The build is deterministic: the same inputs and seed produce byte-identical files.
