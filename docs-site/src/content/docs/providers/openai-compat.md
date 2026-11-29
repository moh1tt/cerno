---
title: OpenAI-compatible
description: Connect Cerno Copilot to OpenAI, OpenRouter, LM Studio, vLLM, or any OpenAI-compatible endpoint.
---

The OpenAI-compatible provider works with any endpoint that follows the OpenAI Chat Completions API format. This includes:

- **OpenAI** (GPT-4o, GPT-4o-mini)
- **OpenRouter** (unified access to many models)
- **LM Studio** (local, GUI-based)
- **vLLM** (self-hosted inference server)
- **Groq** (fast cloud inference)
- **Together AI**, **Perplexity**, and others

## Setup

Add to `.env`:

```env
OPENAI_API_KEY=sk-...          # Required (use any string for keyless endpoints)
OPENAI_BASE_URL=https://api.openai.com/v1   # Optional: change for non-OpenAI endpoints
```

Or configure in **Settings › Providers › OpenAI-compatible**.

## Examples

### OpenAI

```env
OPENAI_API_KEY=sk-...
# OPENAI_BASE_URL not needed (uses OpenAI default)
```

### OpenRouter

```env
OPENAI_API_KEY=sk-or-...
OPENAI_BASE_URL=https://openrouter.ai/api/v1
```

### LM Studio (local)

```env
OPENAI_API_KEY=lm-studio     # any string
OPENAI_BASE_URL=http://localhost:1234/v1
```

### vLLM (self-hosted)

```env
OPENAI_API_KEY=your-token    # or empty string if auth disabled
OPENAI_BASE_URL=http://your-vllm-host:8000/v1
```

## Capabilities

| Capability | Provided |
|------------|----------|
| AI Chat (Copilot) | ✓ |
| Embeddings | ✓ |

## Configuration

| `.env` key | Default | Description |
|-----------|---------|-------------|
| `OPENAI_API_KEY` | — | Required. API key (any string for keyless local endpoints). |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Base URL for the API. |

The `default_model` and `embed_model` can be changed in **Settings › Providers › OpenAI-compatible**.
