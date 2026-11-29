# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ollama provider — local LLM chat + embeddings via the Ollama REST API."""

from __future__ import annotations

from typing import Any, ClassVar

import httpx
from pydantic import BaseModel, Field

from cerno.plugin_sdk import (
    Capability,
    CapabilitySpec,
    Health,
    Provider,
    ProviderContext,
    ProviderError,
)
from cerno.plugin_sdk.schemas import (
    ChatRequest,
    ChatResponse,
    EmbedRequest,
    EmbedResponse,
)

DEFAULT_BASE_URL = "http://localhost:11434"


class OllamaConfig(BaseModel):
    base_url: str = Field(default=DEFAULT_BASE_URL)
    default_model: str = Field(default="llama3.2:3b")
    embed_model: str = Field(default="nomic-embed-text")


class OllamaProvider(Provider):
    id: ClassVar[str] = "ollama"
    display_name: ClassVar[str] = "Ollama (local)"
    homepage: ClassVar[str] = "https://ollama.com"
    requires_key: ClassVar[bool] = False
    config_schema: ClassVar[type[BaseModel]] = OllamaConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.LLM_CHAT: CapabilitySpec(),
        Capability.LLM_EMBED: CapabilitySpec(),
    }

    def __init__(self, config: OllamaConfig, ctx: ProviderContext) -> None:
        self._cfg = config
        self._client = httpx.AsyncClient(
            base_url=config.base_url,
            timeout=120.0,
            headers={"content-type": "application/json"},
        )

    async def healthcheck(self) -> Health:
        try:
            resp = await self._client.get("/api/tags")
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            if not models:
                return Health(
                    ok=False,
                    message="Ollama has no models pulled yet. Run: ollama pull llama3.2:3b",
                )
            return Health(ok=True, message=f"{len(models)} model(s): {', '.join(models[:3])}")
        except Exception as exc:
            return Health(ok=False, message=f"Ollama not reachable at {self._cfg.base_url}: {exc}")

    async def llm_chat(self, req: ChatRequest) -> ChatResponse:
        model = req.model or self._cfg.default_model
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "stream": False,
            "options": {"temperature": req.temperature},
        }
        if req.max_tokens:
            payload["options"]["num_predict"] = req.max_tokens
        if req.json_schema:
            payload["format"] = "json"

        try:
            resp = await self._client.post("/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise ProviderError(f"Ollama chat error: {exc}") from exc

        msg = data.get("message", {})
        content = msg.get("content", "")
        return ChatResponse(
            content=content,
            model=data.get("model", model),
            input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"),
        )

    async def llm_embed(self, req: EmbedRequest) -> EmbedResponse:
        model = req.model or self._cfg.embed_model
        vectors: list[list[float]] = []
        for text in req.texts:
            try:
                resp = await self._client.post(
                    "/api/embed",
                    json={"model": model, "input": text},
                )
                resp.raise_for_status()
                data = resp.json()
                vectors.append(data.get("embeddings", [[]])[0])
            except Exception as exc:
                raise ProviderError(f"Ollama embed error: {exc}") from exc
        return EmbedResponse(vectors=vectors, model=model)

    async def aclose(self) -> None:
        await self._client.aclose()
