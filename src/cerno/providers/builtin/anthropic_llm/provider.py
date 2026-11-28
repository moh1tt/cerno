# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anthropic provider — Claude models via the Anthropic Messages API."""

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
)

API = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-haiku-4-5-20251001"


class AnthropicConfig(BaseModel):
    api_key: SecretStr  # ANTHROPIC_API_KEY
    default_model: str = Field(default=DEFAULT_MODEL)


class AnthropicProvider(Provider):
    id: ClassVar[str] = "anthropic"
    display_name: ClassVar[str] = "Anthropic (Claude)"
    homepage: ClassVar[str] = "https://www.anthropic.com"
    config_schema: ClassVar[type[BaseModel]] = AnthropicConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.LLM_CHAT: CapabilitySpec(),
    }

    def __init__(self, config: AnthropicConfig, ctx: ProviderContext) -> None:
        self._cfg = config
        key = config.api_key.get_secret_value()
        self._client = httpx.AsyncClient(
            base_url=API,
            timeout=60.0,
            headers={
                "x-api-key": key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
        )

    async def healthcheck(self) -> Health:
        try:
            resp = await self._client.get("/models?limit=1")
            resp.raise_for_status()
            data = resp.json()
            if data.get("data"):
                return Health(ok=True, message=f"Key valid; model: {self._cfg.default_model}")
            return Health(ok=True, message="Anthropic key accepted")
        except Exception as exc:
            return Health(ok=False, message=str(exc))

    async def llm_chat(self, req: ChatRequest) -> ChatResponse:
        model = req.model or self._cfg.default_model

        # Anthropic separates system prompt from user messages
        system_parts = [m.content for m in req.messages if m.role == "system"]
        user_messages = [
            {"role": m.role, "content": m.content}
            for m in req.messages
            if m.role != "system"
        ]
        if not user_messages:
            raise ProviderError("At least one non-system message is required")

        payload: dict = {
            "model": model,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "messages": user_messages,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        try:
            resp = await self._client.post("/messages", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise ProviderError(f"Anthropic API error: {exc}") from exc

        content_blocks = data.get("content", [])
        text = "".join(
            b.get("text", "") for b in content_blocks if b.get("type") == "text"
        )
        usage = data.get("usage", {})
        return ChatResponse(
            content=text,
            model=data.get("model", model),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )

    async def aclose(self) -> None:
        await self._client.aclose()
