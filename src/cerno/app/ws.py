# SPDX-License-Identifier: AGPL-3.0-or-later
"""Single multiplexed WebSocket (`/ws`, MD-22).

Client → server:  {"op": "sub" | "unsub", "ch": ["q:AAPL", "b1m:AAPL", "jobs", "events"]}
                  {"op": "ping"}
Server → client:  {"op": "ack", "sub": [...]}            current subscriptions
                  {"op": "msg", "ch": "...", "data": ...}
                  {"op": "pong"} | {"op": "error", "error": "..."}
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

# Topic channels, or per-symbol channels like "q:AAPL", "b1m:BRK.B".
CHANNEL_RE = re.compile(r"^(?:jobs|events|(?:q|b1m):[A-Z0-9.\-^=]{1,20})$")
MAX_SUBSCRIPTIONS = 500


class ClientMessage(BaseModel):
    op: str
    ch: list[str] = []


class Client:
    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.channels: set[str] = set()
        self.send_lock = asyncio.Lock()

    async def send(self, message: dict[str, Any]) -> None:
        async with self.send_lock:
            await self.ws.send_json(message)


class Hub:
    """In-process channel registry. Producers call `publish`; nothing else touches sockets."""

    def __init__(self) -> None:
        self._clients: set[Client] = set()
        self.snapshot: Callable[[str], Any] | None = None
        """Current state of a channel (e.g. the last quote), sent right after subscribing."""

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def subscribers(self, channel: str) -> int:
        return sum(1 for c in self._clients if channel in c.channels)

    def active_channels(self) -> set[str]:
        return set().union(*(c.channels for c in self._clients)) if self._clients else set()

    async def publish(self, channel: str, data: Any) -> int:
        """Send `data` to every subscriber of `channel`; returns how many received it."""
        message = {"op": "msg", "ch": channel, "data": data}
        targets = [c for c in self._clients if channel in c.channels]
        results = await asyncio.gather(*(c.send(message) for c in targets), return_exceptions=True)
        return sum(1 for r in results if not isinstance(r, BaseException))

    async def serve(self, ws: WebSocket) -> None:
        await ws.accept()
        client = Client(ws)
        self._clients.add(client)
        try:
            while True:
                raw = await ws.receive_json()
                await self._handle(client, raw)
        except WebSocketDisconnect:
            pass
        finally:
            self._clients.discard(client)

    async def _handle(self, client: Client, raw: Any) -> None:
        try:
            msg = ClientMessage.model_validate(raw)
        except ValidationError:
            await client.send({"op": "error", "error": "invalid message"})
            return
        if msg.op == "ping":
            await client.send({"op": "pong"})
            return
        if msg.op not in {"sub", "unsub"}:
            await client.send({"op": "error", "error": f"unknown op: {msg.op}"})
            return
        invalid = [ch for ch in msg.ch if not CHANNEL_RE.match(ch)]
        if invalid:
            await client.send({"op": "error", "error": f"invalid channels: {invalid}"})
            return
        added: list[str] = []
        if msg.op == "sub":
            if len(client.channels | set(msg.ch)) > MAX_SUBSCRIPTIONS:
                await client.send({"op": "error", "error": "too many subscriptions"})
                return
            added = [ch for ch in dict.fromkeys(msg.ch) if ch not in client.channels]
            client.channels.update(msg.ch)
        else:
            client.channels.difference_update(msg.ch)
        await client.send({"op": "ack", "sub": sorted(client.channels)})
        for channel in added:
            data = self.snapshot(channel) if self.snapshot else None
            if data is not None:
                await client.send({"op": "msg", "ch": channel, "data": data})


router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    hub: Hub = ws.app.state.hub
    await hub.serve(ws)
