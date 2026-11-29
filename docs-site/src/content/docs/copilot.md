---
title: Copilot (AI research assistant)
description: Use Cerno Copilot to ask research questions grounded in live data.
---

Cerno Copilot is a tool-calling research assistant that answers questions by querying Cerno's own APIs — every number is cited. It never invents data.

> Copilot is entirely optional. The app is fully functional without it.

## Quick start

1. **Install Ollama** (local, free, private):
   ```bash
   # Mac
   brew install ollama
   ollama pull llama3.2:3b   # 2 GB — good quality/speed balance
   ollama serve
   ```
   Or use the bundled profile:
   ```bash
   docker compose --profile llm up
   ```

2. **Open the drawer**: press `⌘J` (Mac) / `Ctrl+J` (Windows/Linux), or click the Copilot button in the toolbar.

3. **Ask a question**:
   - "Why is NVDA down today?"
   - "Compare AVGO vs MRVL on quality and valuation"
   - "Find small-cap suppliers to hyperscalers with improving revisions"

## What it can do

| Capability | Example question |
|------------|-----------------|
| Explain moves | "Why is SMCI down 12% today?" |
| Compare stocks | "Compare AVGO vs MRVL on quality and valuation" |
| Factor scores | "What is AAPL's momentum score?" |
| Graph context | "Which of my holdings are exposed to Taiwan supply chains?" |
| Screen generation | "Find small-cap suppliers to hyperscalers" |
| News summary | "What's the latest news on TSLA?" |
| Earnings prep | "Prep me for NVDA's next earnings" |

## Supported LLM backends

| Provider | Config key | Notes |
|----------|-----------|-------|
| **Ollama** (recommended) | `OLLAMA_BASE_URL` | Local, free, fully private. Default `http://localhost:11434`. |
| Anthropic (Claude) | `ANTHROPIC_API_KEY` | Cloud. Fastest, highest quality. |
| OpenAI-compatible | `OPENAI_API_KEY` + optional `OPENAI_BASE_URL` | Works with OpenAI, OpenRouter, LM Studio, vLLM. |

Add keys in **Settings › Providers** or in `.env`.

## Citation contract

Every response is structured as citation blocks. Numeric claims are marked `[^0]`, `[^1]`… and each superscript links to the tool result it came from. If a number isn't in a tool result, the Copilot won't state it.

## Guardrails

- No buy/sell recommendations or price targets — answers are reframed as analysis.
- Drafted notes include a research disclaimer.
- Cloud providers: set a daily token cap in Settings to control cost.
- Local model (Ollama): nothing leaves your machine.

## Recommended Ollama models

| Model | Size | Notes |
|-------|------|-------|
| `llama3.2:3b` | 2 GB | Fast, good for simple lookups |
| `llama3.1:8b` | 5 GB | Better reasoning |
| `qwen2.5:7b` | 4.4 GB | Strong at structured JSON output |
| `mistral-nemo` | 7 GB | Good instruction-following |

Pull a model: `ollama pull <model>`. Then set `default_model` in Settings › Providers › Ollama.
