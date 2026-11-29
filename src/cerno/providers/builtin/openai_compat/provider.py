# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenAI-compatible provider — works with OpenAI, OpenRouter, LM Studio, vLLM, etc."""

from __future__ import annotations

from typing import ClassVar

import httpx
from pydantic import BaseModel, Field, SecretStr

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

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class OpenAICompatConfig(BaseModel):
    api_key: SecretStr  # OPENAI_API_KEY (or any value for keyless endpoints)
    base_url: str = Field(default=DEFAULT_BASE_URL)
    default_model: str = Field(default="gpt-4o-mini")
    embed_model: str = Field(default="text-embedding-3-small")


class OpenAICompatProvider(Provider):
    id: ClassVar[str] = "openai"
    display_name: ClassVar[str] = "OpenAI-compatible"
    homepage: ClassVar[str] = "https://platform.openai.com"
    config_schema: ClassVar[type[BaseModel]] = OpenAICompatConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.LLM_CHAT: CapabilitySpec(),
        Capability.LLM_EMBED: CapabilitySpec(),
    }

    def __init__(self, config: OpenAICompatConfig, ctx: ProviderContext) -> None:
        self._cfg = config
        key = config.api_key.get_secret_value()
        headers: dict[str, str] = {"content-type": "application/json"}
        if key:
            headers["authorization"] = f"Bearer {key}"
        self._client = httpx.AsyncClient(
            base_url=config.base_url,
            timeout=60.0,
            headers=headers,
        )

    async def healthcheck(self) -> Health:
        try:
            resp = await self._client.get("/models")
            resp.raise_for_status()
            models = resp.json().get("data", [])
            if models:
                return Health(ok=True, message=f"{len(models)} model(s) available")
            return Health(ok=True, message="Endpoint reachable")
        except Exception as exc:
            return Health(ok=False, message=str(exc))

    async def llm_chat(self, req: ChatRequest) -> ChatResponse:
        model = req.model or self._cfg.default_model
        payload: dict = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        if req.json_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": req.json_schema, "strict": True},
            }

        try:
            resp = await self._client.post("/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise ProviderError(f"OpenAI-compat error: {exc}") from exc

        choices = data.get("choices", [])
        content = choices[0]["message"]["content"] if choices else ""
        usage = data.get("usage", {})
        return ChatResponse(
            content=content,
            model=data.get("model", model),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )

    async def llm_embed(self, req: EmbedRequest) -> EmbedResponse:
        model = req.model or self._cfg.embed_model
        try:
            resp = await self._client.post(
                "/embeddings",
                json={"model": model, "input": req.texts},
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise ProviderError(f"OpenAI-compat embed error: {exc}") from exc

        sorted_data = sorted(data.get("data", []), key=lambda d: d["index"])
        vectors = [d["embedding"] for d in sorted_data]
        return EmbedResponse(vectors=vectors, model=model)

    async def aclose(self) -> None:
        await self._client.aclose()
