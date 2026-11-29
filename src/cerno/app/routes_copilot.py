# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copilot chat endpoint (M8, CP-1..7) — Server-Sent Events stream."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from cerno.nlp.llm import (
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolCallEvent,
    ToolResultEvent,
    run_copilot,
)
from cerno.nlp.tools import CopilotContext
from cerno.plugin_sdk import Capability
from cerno.providers import ProviderLayer
from cerno.storage import Storage

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["copilot"])

NEEDS = [Capability.LLM_CHAT]


class ChatTurn(BaseModel):
    role: str = Field(pattern=r"^(user|assistant)$")
    content: str = Field(min_length=1, max_length=8000)


class CopilotChatRequest(BaseModel):
    messages: list[ChatTurn] = Field(min_length=1, max_length=50)
    page_context: str = Field(default="", max_length=500)


def _sse(event: str, data: Any) -> str:
    """Format one SSE frame."""
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def _stream(
    messages: list[dict[str, str]],
    layer: ProviderLayer,
    ctx: CopilotContext,
    page_context: str,
) -> AsyncIterator[str]:
    missing = layer.router.missing(NEEDS)
    if missing:
        yield _sse(
            "error",
            {"message": "No LLM provider configured. Add Ollama or a cloud API key."},
        )
        yield _sse("done", {"blocks": []})
        return

    async for event in run_copilot(messages, layer, ctx, page_context):
        if isinstance(event, ToolCallEvent):
            yield _sse(
                "tool_call",
                {"name": event.name, "args": event.args},
            )
        elif isinstance(event, ToolResultEvent):
            yield _sse(
                "tool_result",
                {"id": event.id, "name": event.name, "summary": event.summary},
            )
        elif isinstance(event, TokenEvent):
            yield _sse("token", {"text": event.text})
        elif isinstance(event, DoneEvent):
            yield _sse("done", {"blocks": event.blocks})
        elif isinstance(event, ErrorEvent):
            yield _sse("error", {"message": event.message})
            yield _sse("done", {"blocks": []})


@router.post("/copilot/chat", operation_id="copilotChat")
async def copilot_chat(
    request: Request,
    body: CopilotChatRequest,
) -> StreamingResponse:
    """Stream a Copilot response as Server-Sent Events.

    Events:
    - `tool_call`  — {name, args}
    - `tool_result` — {id, name, summary}
    - `token`      — {text}
    - `done`       — {blocks: [{text, citations}]}
    - `error`      — {message}
    """
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    ctx = CopilotContext(storage=storage, providers=layer)

    messages = [{"role": t.role, "content": t.content} for t in body.messages]
    return StreamingResponse(
        _stream(messages, layer, ctx, body.page_context),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/copilot/status", operation_id="copilotStatus")
async def copilot_status(request: Request) -> dict[str, Any]:
    """Whether an LLM provider is configured."""
    layer: ProviderLayer = request.app.state.providers
    missing = layer.router.missing(NEEDS)
    return {
        "available": not missing,
        "missing_capabilities": missing,
    }
