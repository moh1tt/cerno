# SPDX-License-Identifier: AGPL-3.0-or-later
import anyio
from fastapi.testclient import TestClient

from cerno.app.ws import Hub


def test_subscribe_and_unsubscribe(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"op": "sub", "ch": ["q:AAPL", "jobs"]})
        assert ws.receive_json() == {"op": "ack", "sub": ["jobs", "q:AAPL"]}
        ws.send_json({"op": "unsub", "ch": ["jobs"]})
        assert ws.receive_json() == {"op": "ack", "sub": ["q:AAPL"]}


def test_ping_and_errors(client: TestClient) -> None:
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"op": "ping"})
        assert ws.receive_json() == {"op": "pong"}
        ws.send_json({"op": "sub", "ch": ["q:aapl; drop"]})
        assert ws.receive_json()["op"] == "error"
        ws.send_json({"op": "dance"})
        assert ws.receive_json()["error"] == "unknown op: dance"
        ws.send_json({"nope": 1})
        assert ws.receive_json() == {"op": "error", "error": "invalid message"}


def test_publish_reaches_only_subscribers(client: TestClient) -> None:
    hub: Hub = client.app.state.hub  # type: ignore[attr-defined]
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        a.send_json({"op": "sub", "ch": ["q:MSFT"]})
        a.receive_json()
        b.send_json({"op": "sub", "ch": ["q:NVDA"]})
        b.receive_json()
        assert hub.active_channels() == {"q:MSFT", "q:NVDA"}

        delivered = client.portal.call(hub.publish, "q:MSFT", {"p": 420.5})  # type: ignore[attr-defined]
        assert delivered == 1
        assert a.receive_json() == {"op": "msg", "ch": "q:MSFT", "data": {"p": 420.5}}
    anyio.run(anyio.sleep, 0)
    assert hub.client_count == 0
