---
title: Ollama
description: Run AI Copilot locally with Ollama — private, free, and no API key needed.
---

Ollama runs large language models locally on your machine. It's the recommended way to use Cerno Copilot because it's **completely private** — no data leaves your machine.

## Setup

### Docker (recommended)

Add the `llm` profile when starting Cerno:

```bash
docker compose --profile llm up
```

This starts Ollama alongside Cerno and automatically configures the connection. By default it pulls `llama3.2:3b` (2 GB).

### Manual

1. **Install Ollama**: download from [ollama.com](https://ollama.com) or:
   ```bash
   # Mac
   brew install ollama

   # Linux
   curl -fsSL https://ollama.com/install.sh | sh
   ```

2. **Pull a model**:
   ```bash
   ollama pull llama3.2:3b    # 2 GB, fast
   ollama pull llama3.1:8b    # 5 GB, better reasoning
   ```

3. **Start Ollama** (if not already running as a service):
   ```bash
   ollama serve
   ```

4. **Configure Cerno**: the default base URL `http://localhost:11434` works without any `.env` change. If Ollama runs on a different host, set:
   ```env
   OLLAMA_BASE_URL=http://your-host:11434
   ```

## Capabilities

| Capability | Provided |
|------------|----------|
| AI Chat (Copilot) | ✓ |
| Embeddings | ✓ |

## Recommended models

| Model | Size | Strengths |
|-------|------|-----------|
| `llama3.2:3b` | 2 GB | Fast, good for simple Q&A |
| `llama3.1:8b` | 5 GB | Better multi-step reasoning |
| `qwen2.5:7b` | 4.4 GB | Strong structured output |
| `mistral-nemo` | 7 GB | Good instruction-following |
| `phi3.5` | 2.2 GB | Very fast on Apple Silicon |

## GPU acceleration

Ollama auto-detects and uses your GPU. On Apple Silicon, Metal is used automatically. On Linux, CUDA and ROCm are supported.

## Configuration

| `.env` key | Default | Description |
|-----------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |

The `default_model` and `embed_model` can be changed in **Settings › Providers › Ollama**.

## Privacy

When using Ollama, **all inference runs locally**. No prompts, queries, or responses are sent to any external service. This includes the Copilot's tool calls, which query your local DuckDB database.
