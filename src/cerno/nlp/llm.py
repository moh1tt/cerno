# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copilot agentic loop (M8 §3): tool-calling, citation contract, streaming events.

The loop uses a JSON ReAct approach so it works uniformly across all three supported
LLM backends (Ollama, Anthropic, OpenAI-compatible) without per-provider tool APIs.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from cerno.nlp.tools import TOOLS, CopilotContext, execute_tool
from cerno.plugin_sdk import Capability
from cerno.plugin_sdk.schemas import ChatMessage, ChatRequest, ChatResponse
from cerno.providers import ProviderLayer

log = logging.getLogger(__name__)

MAX_TURNS = 8  # max tool-call rounds per chat turn
_TOOL_NAMES = set(TOOLS.keys())

# ---------------------------------------------------------------------------
# Event types streamed over SSE
# ---------------------------------------------------------------------------


@dataclass
class ToolCallEvent:
    name: str
    args: dict[str, Any]


@dataclass
class ToolResultEvent:
    id: str
    name: str
    summary: str
    data: dict[str, Any]


@dataclass
class TokenEvent:
    text: str


@dataclass
class DoneEvent:
    blocks: list[dict[str, Any]]


@dataclass
class ErrorEvent:
    message: str


CopilotEvent = ToolCallEvent | ToolResultEvent | TokenEvent | DoneEvent | ErrorEvent


# ---------------------------------------------------------------------------
# Citation block builder
# ---------------------------------------------------------------------------


def _build_blocks(text: str, tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split text into citation blocks.

    Each `[^tr_N]` marker in the LLM output references a tool result.
    Format: {text, citations:[{type, id, span}]}
    """
    if not tool_results:
        return [{"text": text, "citations": []}]

    result_ids = {r["id"] for r in tool_results}
    # Find all citation markers in order
    pattern = re.compile(r"\[\^(tr_\d+)\]")
    parts: list[dict[str, Any]] = []
    last = 0
    pending_cites: list[dict[str, str]] = []

    for m in pattern.finditer(text):
        ref_id = m.group(1)
        if ref_id not in result_ids:
            continue
        # Text before this citation
        segment = text[last : m.start()]
        if segment or not parts:
            if pending_cites and parts:
                parts[-1]["citations"].extend(pending_cites)
                pending_cites = []
            parts.append({"text": segment, "citations": []})
        pending_cites.append({"type": "tool_result", "id": ref_id, "span": m.group(0)})
        last = m.end()

    # Remaining text
    tail = text[last:]
    if pending_cites:
        if parts:
            parts[-1]["citations"].extend(pending_cites)
        else:
            parts.append({"text": tail, "citations": pending_cites})
    elif tail:
        parts.append({"text": tail, "citations": []})

    return parts if parts else [{"text": text, "citations": []}]


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_SYSTEM = """\
You are Cerno Copilot, a research assistant for an investment terminal.
Answer questions by calling the available tools — NEVER invent numbers.
Every numeric claim must cite its tool result using [^tr_N] notation.

RULES:
1. Use tools to look up data before making any numeric statement.
2. No buy/sell recommendations or price targets. Reframe as analysis.
3. All responses must be grounded in tool results.
4. Respond ONLY with valid JSON in one of two forms:

FORM A — Tool call (when you need to look something up):
{{"type":"tool_call","name":"<tool_name>","args":{{...}}}}

FORM B — Final answer (when you have enough data):
{{"type":"answer","text":"<your full answer with [^tr_N] citations>"}}

Available tools:
{tools_json}

Current context: {context}
"""

_DISCLAIMER = (
    "\n\n---\n*This analysis is for research purposes only and does not constitute "
    "financial advice.*"
)


def _make_system(ctx_str: str) -> str:
    tools_desc = "\n".join(
        f"- {name}: {spec['description']}" for name, spec in TOOLS.items()
    )
    return _SYSTEM.format(tools_json=tools_desc, context=ctx_str)


# ---------------------------------------------------------------------------
# Main agentic loop
# ---------------------------------------------------------------------------


async def run_copilot(
    messages: list[dict[str, str]],
    layer: ProviderLayer,
    ctx: CopilotContext,
    page_context: str = "none",
) -> AsyncIterator[CopilotEvent]:
    """Async generator that runs the tool-calling loop and yields `CopilotEvent`s."""
    async for event in _run(messages, layer, ctx, page_context):
        yield event


async def _run(
    messages: list[dict[str, str]],
    layer: ProviderLayer,
    ctx: CopilotContext,
    page_context: str,
) -> AsyncIterator[CopilotEvent]:
    if not layer.router.chain(Capability.LLM_CHAT):
        yield ErrorEvent(message="No LLM provider configured. Add Ollama or a cloud API key.")
        return

    system_msg = _make_system(page_context)
    history: list[ChatMessage] = [
        ChatMessage(role="system", content=system_msg),
        *[
            ChatMessage(role=m["role"], content=m["content"])  # type: ignore[arg-type]
            for m in messages
        ],
    ]

    tool_results: list[dict[str, Any]] = []
    tr_counter = 0

    for _turn in range(MAX_TURNS):
        req = ChatRequest(messages=history, temperature=0.0, max_tokens=2048)
        try:
            routed = await layer.router.call(Capability.LLM_CHAT, req, use_cache=False)
            resp: ChatResponse = routed.data
        except Exception as exc:
            log.exception("LLM call failed")
            yield ErrorEvent(message=f"LLM error: {exc}")
            return

        raw = resp.content.strip()

        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw.strip())

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # Model didn't follow JSON format — treat as final text answer
            yield TokenEvent(text=raw)
            yield DoneEvent(blocks=_build_blocks(raw, tool_results))
            return

        if not isinstance(parsed, dict):
            yield ErrorEvent(message="Unexpected LLM output format")
            return

        resp_type = parsed.get("type")

        if resp_type == "tool_call":
            tool_name = parsed.get("name", "")
            tool_args = parsed.get("args", {})
            if tool_name not in _TOOL_NAMES:
                # Unknown tool — stop
                yield ErrorEvent(message=f"LLM requested unknown tool: {tool_name!r}")
                return

            yield ToolCallEvent(name=tool_name, args=tool_args)

            try:
                result_data = await execute_tool(tool_name, tool_args, ctx)
            except Exception as exc:
                log.exception("Tool %s failed", tool_name)
                result_data = {"error": str(exc)}

            tr_id = f"tr_{tr_counter}"
            tr_counter += 1
            summary = _summarise_tool(tool_name, tool_args, result_data)
            tool_results.append({"id": tr_id, "name": tool_name, "data": result_data})
            yield ToolResultEvent(id=tr_id, name=tool_name, summary=summary, data=result_data)

            # Feed result back as an assistant + user message pair
            history.append(ChatMessage(role="assistant", content=raw))
            history.append(
                ChatMessage(
                    role="user",
                    content=(
                        f"Tool result [{tr_id}] from {tool_name}:\n"
                        f"{json.dumps(result_data, default=str)}\n\n"
                        f"Continue. When done, provide a final answer (type=answer) "
                        f"citing results with [^{tr_id}] notation."
                    ),
                )
            )
            continue

        if resp_type == "answer":
            answer_text = parsed.get("text", "")
            # Add research disclaimer if drafting a note
            if any(w in answer_text.lower() for w in ("bull", "bear", "thesis", "note")):
                answer_text += _DISCLAIMER
            yield TokenEvent(text=answer_text)
            yield DoneEvent(blocks=_build_blocks(answer_text, tool_results))
            return

        # Fallback: unrecognised format, treat content as text
        fallback = parsed.get("text") or raw
        yield TokenEvent(text=fallback)
        yield DoneEvent(blocks=_build_blocks(fallback, tool_results))
        return

    # Exceeded max turns
    yield ErrorEvent(message="Copilot reached the maximum number of reasoning steps.")


def _summarise_tool(name: str, args: dict[str, Any], result: dict[str, Any]) -> str:
    """One-line human-readable summary for the collapsible tool step in the UI."""
    sym = args.get("symbol", "")
    if name == "get_quote":
        last = result.get("last")
        return f"Looked up {sym} quote: ${last}" if last else f"Looked up {sym} quote"
    if name == "get_fundamentals":
        n = len(result.get("fundamentals", []))
        return f"Fetched {n} fundamental metric(s) for {sym}"
    if name == "get_factor_scores":
        n = len(result.get("factors", []))
        return f"Fetched {n} factor score(s) for {sym}"
    if name == "search_news":
        n = len(result.get("items", []))
        label = sym or args.get("query", "")
        return f"Found {n} news item(s) for {label!r}"
    if name == "get_graph_neighbors":
        n = len(result.get("neighbors", []))
        return f"Found {n} supply-chain neighbor(s) for {sym}"
    if name == "run_screen":
        total = result.get("total_matching", 0)
        return f"Screen returned {total} match(es)"
    return f"Called {name}"
