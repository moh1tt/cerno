---
title: Anthropic (Claude)
description: Use Claude models for Cerno Copilot via the Anthropic API.
---

The Anthropic provider connects Cerno Copilot to Anthropic's Claude models. Claude is well-suited to financial research tasks: strong at following instructions, citing sources, and refusing to invent data.

## Setup

1. Get an API key at [console.anthropic.com](https://console.anthropic.com).
2. Add it to `.env`:
   ```env
   ANTHROPIC_API_KEY=sk-ant-...
   ```
   Or configure it in **Settings › Providers › Anthropic**.

## Capabilities

| Capability | Provided |
|------------|----------|
| AI Chat (Copilot) | ✓ |
| Embeddings | — |

## Recommended models

| Model | Speed | Quality | Notes |
|-------|-------|---------|-------|
| `claude-haiku-4-5-20251001` | Very fast | Good | Default; lowest cost |
| `claude-sonnet-4-6` | Fast | Excellent | Recommended for research |
| `claude-opus-4-8` | Slower | Best | Most capable |

The default model is `claude-haiku-4-5-20251001`. Change it in **Settings › Providers › Anthropic**.

## Configuration

| `.env` key | Description |
|-----------|-------------|
| `ANTHROPIC_API_KEY` | Required. Your Anthropic API key. |

## Cost management

Set a **daily token cap** in **Settings › Providers › Anthropic** to limit spend. The cap applies per calendar day (UTC).

Prompt caching is used automatically when the same system prompt is re-used across turns, reducing costs for long research sessions.

## Privacy

Queries and tool results are sent to Anthropic's API. Anthropic's data usage policy applies. Consider Ollama for fully private usage.
