# SPDX-License-Identifier: AGPL-3.0-or-later
"""Groq provider — fast cloud inference via the Groq OpenAI-compatible API.

Free tier available at console.groq.com (no credit card required).
Set GROQ_API_KEY to enable.
"""

from __future__ import annotations

from typing import Any, ClassVar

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
from cerno.plugin_sdk.schemas import ChatRequest, ChatResponse

API = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "qwen/qwen3.8-27b"


class GroqConfig(BaseModel):
    api_key: SecretStr  # GROQ_API_KEY
    default_model: str = Field(default=DEFAULT_MODEL)


class GroqProvider(Provider):
    id: ClassVar[str] = "groq"
    display_name: ClassVar[str] = "Groq (free tier)"
    homepage: ClassVar[str] = "https://console.groq.com"
    config_schema: ClassVar[type[BaseModel]] = GroqConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.LLM_CHAT: CapabilitySpec(),
    }

    def __init__(self, config: GroqConfig, ctx: ProviderContext) -> None:
        self._cfg = config
        self._client = httpx.AsyncClient(
            base_url=API,
            timeout=60.0,
            headers={
                "authorization": f"Bearer {config.api_key.get_secret_value()}",
                "content-type": "application/json",
            },
        )

    async def healthcheck(self) -> Health:
        try:
            resp = await self._client.get("/models")
            resp.raise_for_status()
            models = [m["id"] for m in resp.json().get("data", [])]
            return Health(
                ok=True,
                message=f"{len(models)} model(s) available; using {self._cfg.default_model}",
            )
        except Exception as exc:
            return Health(ok=False, message=str(exc))

    async def llm_chat(self, req: ChatRequest) -> ChatResponse:
        model = req.model or self._cfg.default_model
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        try:
            resp = await self._client.post("/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise ProviderError(f"Groq API error: {exc}") from exc

        choices = data.get("choices", [])
        content = choices[0]["message"]["content"] if choices else ""
        usage = data.get("usage", {})
        return ChatResponse(
            content=content,
            model=data.get("model", model),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )

    async def aclose(self) -> None:
        await self._client.aclose()
