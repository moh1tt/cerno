# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copilot unit tests (P3-05, M8).

Tests cover:
- Citation block builder
- Tool summariser
- Tool dispatcher (with mocked context)
- Agentic loop (with mocked LLM router)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cerno.nlp.llm import (
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolCallEvent,
    ToolResultEvent,
    _build_blocks,
    _run,
    _summarise_tool,
)
from cerno.nlp.tools import CopilotContext


# ---------------------------------------------------------------------------
# Citation block builder
# ---------------------------------------------------------------------------


def test_build_blocks_no_tools():
    blocks = _build_blocks("Simple answer.", [])
    assert len(blocks) == 1
    assert blocks[0]["text"] == "Simple answer."
    assert blocks[0]["citations"] == []


def test_build_blocks_with_citation():
    text = "Revenue grew 20%[^tr_0] last year."
    tool_results = [{"id": "tr_0", "name": "get_fundamentals", "data": {}}]
    blocks = _build_blocks(text, tool_results)
    # Should split around the citation
    all_text = "".join(b["text"] for b in blocks)
    assert "Revenue grew 20%" in all_text
    all_cites = [c for b in blocks for c in b["citations"]]
    assert any(c["id"] == "tr_0" for c in all_cites)


def test_build_blocks_unknown_ref_ignored():
    text = "Price is $500[^unknown]."
    blocks = _build_blocks(text, [])
    assert blocks[0]["text"] == "Price is $500[^unknown]."
    assert blocks[0]["citations"] == []


def test_build_blocks_multiple_citations():
    text = "Stock A[^tr_0] and stock B[^tr_1] are rising."
    results = [
        {"id": "tr_0", "name": "get_quote", "data": {}},
        {"id": "tr_1", "name": "get_quote", "data": {}},
    ]
    blocks = _build_blocks(text, results)
    ids = {c["id"] for b in blocks for c in b["citations"]}
    assert "tr_0" in ids
    assert "tr_1" in ids


# ---------------------------------------------------------------------------
# Tool summariser
# ---------------------------------------------------------------------------


def test_summarise_get_quote_with_price():
    summary = _summarise_tool("get_quote", {"symbol": "NVDA"}, {"last": 875.4})
    assert "NVDA" in summary
    assert "875.4" in summary


def test_summarise_get_quote_no_price():
    summary = _summarise_tool("get_quote", {"symbol": "NVDA"}, {"error": "no data"})
    assert "NVDA" in summary


def test_summarise_search_news():
    summary = _summarise_tool(
        "search_news",
        {"symbol": "AAPL", "limit": 3},
        {"items": [{}, {}, {}]},
    )
    assert "3" in summary


def test_summarise_run_screen():
    summary = _summarise_tool("run_screen", {"query": "pe_ttm < 15"}, {"total_matching": 42})
    assert "42" in summary


def test_summarise_unknown_tool():
    summary = _summarise_tool("magic_tool", {}, {})
    assert "magic_tool" in summary


# ---------------------------------------------------------------------------
# Agentic loop — mocked LLM
# ---------------------------------------------------------------------------


def _make_layer(responses: list[str]) -> MagicMock:
    """Build a mock ProviderLayer that returns canned ChatResponse content strings."""
    from cerno.plugin_sdk.schemas import ChatResponse

    layer = MagicMock()
    layer.router.chain.return_value = ["ollama"]  # Non-empty → provider available
    layer.router.missing.return_value = []

    call_responses = [
        MagicMock(data=ChatResponse(content=r, model="test")) for r in responses
    ]
    layer.router.call = AsyncMock(side_effect=call_responses)
    return layer


def _make_ctx() -> CopilotContext:
    storage = MagicMock()
    return CopilotContext(storage=storage)


@pytest.mark.asyncio
async def test_loop_direct_answer():
    """Model answers immediately without calling any tools."""
    answer = json.dumps({"type": "answer", "text": "NVDA is at $875."})
    layer = _make_layer([answer])
    ctx = _make_ctx()

    events = []
    async for e in _run([{"role": "user", "content": "What is NVDA's price?"}], layer, ctx, ""):
        events.append(e)

    tokens = [e for e in events if isinstance(e, TokenEvent)]
    dones = [e for e in events if isinstance(e, DoneEvent)]
    assert tokens and tokens[0].text == "NVDA is at $875."
    assert dones


@pytest.mark.asyncio
async def test_loop_no_provider():
    """When no LLM provider is configured, yields ErrorEvent immediately."""
    layer = MagicMock()
    layer.router.chain.return_value = []  # No providers
    ctx = _make_ctx()

    events = []
    async for e in _run([{"role": "user", "content": "hi"}], layer, ctx, ""):
        events.append(e)

    assert any(isinstance(e, ErrorEvent) for e in events)


@pytest.mark.asyncio
async def test_loop_tool_then_answer():
    """Model calls a tool, gets result, then provides final answer."""
    tool_call = json.dumps({"type": "tool_call", "name": "get_quote", "args": {"symbol": "TSLA"}})
    final = json.dumps({"type": "answer", "text": "TSLA is at $250.[^tr_0]"})
    layer = _make_layer([tool_call, final])

    ctx = _make_ctx()
    mock_result = {"symbol": "TSLA", "last": 250.0}

    with patch(
        "cerno.nlp.llm.execute_tool",
        new=AsyncMock(return_value=mock_result),
    ):
        events = []
        async for e in _run(
            [{"role": "user", "content": "What is TSLA?"}], layer, ctx, ""
        ):
            events.append(e)

    tool_calls = [e for e in events if isinstance(e, ToolCallEvent)]
    tool_results = [e for e in events if isinstance(e, ToolResultEvent)]
    tokens = [e for e in events if isinstance(e, TokenEvent)]
    dones = [e for e in events if isinstance(e, DoneEvent)]

    assert tool_calls and tool_calls[0].name == "get_quote"
    assert tool_results and tool_results[0].id == "tr_0"
    assert tokens
    assert dones
    # Citation should reference the tool result
    done = dones[0]
    all_cites = [c for b in done.blocks for c in b["citations"]]
    assert any(c["id"] == "tr_0" for c in all_cites)


@pytest.mark.asyncio
async def test_loop_invalid_json_fallback():
    """When model outputs non-JSON text, treat it as a plain text answer."""
    layer = _make_layer(["Here is my plain text answer."])
    ctx = _make_ctx()

    events = []
    async for e in _run([{"role": "user", "content": "hi"}], layer, ctx, ""):
        events.append(e)

    tokens = [e for e in events if isinstance(e, TokenEvent)]
    assert tokens
    assert "plain text" in tokens[0].text


@pytest.mark.asyncio
async def test_loop_unknown_tool_error():
    """Model requests a non-existent tool → yields ErrorEvent."""
    bad = json.dumps({"type": "tool_call", "name": "fly_to_moon", "args": {}})
    layer = _make_layer([bad])
    ctx = _make_ctx()

    events = []
    async for e in _run([{"role": "user", "content": "hi"}], layer, ctx, ""):
        events.append(e)

    assert any(isinstance(e, ErrorEvent) for e in events)


@pytest.mark.asyncio
async def test_loop_tool_error_continues():
    """If a tool raises, the loop passes the error back to the model."""
    tool_call = json.dumps({"type": "tool_call", "name": "get_quote", "args": {"symbol": "BAD"}})
    final = json.dumps({"type": "answer", "text": "Could not get the quote."})
    layer = _make_layer([tool_call, final])
    ctx = _make_ctx()

    with patch(
        "cerno.nlp.llm.execute_tool",
        new=AsyncMock(side_effect=RuntimeError("DB error")),
    ):
        events = []
        async for e in _run([{"role": "user", "content": "Get BAD price"}], layer, ctx, ""):
            events.append(e)

    tokens = [e for e in events if isinstance(e, TokenEvent)]
    assert tokens  # Still gets a final answer


@pytest.mark.asyncio
async def test_loop_disclaimer_on_note():
    """Answers containing 'bull'/'bear'/'thesis'/'note' get a research disclaimer."""
    answer = json.dumps({"type": "answer", "text": "Here is a bull thesis on NVDA."})
    layer = _make_layer([answer])
    ctx = _make_ctx()

    events = []
    async for e in _run([{"role": "user", "content": "Draft a note"}], layer, ctx, ""):
        events.append(e)

    tokens = [e for e in events if isinstance(e, TokenEvent)]
    assert tokens
    assert "research purposes only" in tokens[0].text
