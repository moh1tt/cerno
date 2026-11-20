# SPDX-License-Identifier: Apache-2.0
"""WebSocket access for streaming capabilities.

Plugins open sockets through `ctx.ws_connect(url)` rather than importing a client
library, so the host can swap the transport (and the contract kit can replay
recorded frames)::

    async with self.ctx.ws_connect(url) as ws:
        await ws.send(json.dumps({"type": "subscribe", "symbol": "AAPL"}))
        while True:
            frame = await ws.recv()   # raises WebSocketClosedError when the peer goes away
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, Protocol


class WebSocketClosedError(Exception):
    """The connection ended (closed by the peer, network loss, or end of a replay)."""


class WebSocket(Protocol):
    async def send(self, message: str) -> None: ...

    async def recv(self) -> str | bytes: ...


WsConnect = Callable[[str], AbstractAsyncContextManager[WebSocket]]
"""Open a socket to `url`; usable as `async with ctx.ws_connect(url) as ws`."""


class _WebsocketsAdapter:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    async def send(self, message: str) -> None:
        from websockets.exceptions import ConnectionClosed

        try:
            await self._conn.send(message)
        except ConnectionClosed as exc:
            raise WebSocketClosedError(str(exc.rcvd or "closed")) from None

    async def recv(self) -> str | bytes:
        from websockets.exceptions import ConnectionClosed

        try:
            frame: str | bytes = await self._conn.recv()
        except ConnectionClosed as exc:
            raise WebSocketClosedError(str(exc.rcvd or "closed")) from None
        return frame


@asynccontextmanager
async def default_ws_connect(url: str) -> AsyncIterator[WebSocket]:
    """Connect with the `websockets` library (imported lazily)."""
    from websockets.asyncio.client import connect

    async with connect(url, open_timeout=10, max_size=2**22) as conn:
        yield _WebsocketsAdapter(conn)
