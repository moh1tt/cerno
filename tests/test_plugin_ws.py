# SPDX-License-Identifier: AGPL-3.0-or-later
"""Default WebSocket connector against a loopback server (no internet)."""

from __future__ import annotations

import pytest
from websockets.asyncio.server import ServerConnection, serve

from cerno.plugin_sdk import WebSocketClosedError
from cerno.plugin_sdk.ws import default_ws_connect


@pytest.mark.asyncio
async def test_default_connector_sends_receives_and_reports_close() -> None:
    async def handler(conn: ServerConnection) -> None:
        message = await conn.recv()
        await conn.send(f"echo:{message}")
        await conn.close()

    async with serve(handler, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        async with default_ws_connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send("hi")
            assert await ws.recv() == "echo:hi"
            with pytest.raises(WebSocketClosedError):
                await ws.recv()
            with pytest.raises(WebSocketClosedError):
                await ws.send("again")
