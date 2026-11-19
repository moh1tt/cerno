# SPDX-License-Identifier: AGPL-3.0-or-later
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from cerno.app.auth import COOKIE_NAME
from cerno.app.main import create_app
from tests.conftest import make_settings


@pytest.fixture
def lan_client(tmp_path: Path) -> Iterator[TestClient]:
    settings = make_settings(tmp_path, cerno_host="0.0.0.0", cerno_password="hunter2")
    with TestClient(create_app(settings, serve_spa=False)) as c:
        yield c


def test_health_stays_open(lan_client: TestClient) -> None:
    assert lan_client.get("/api/v1/health").status_code == 200


def test_requires_password(lan_client: TestClient) -> None:
    r = lan_client.get("/api/openapi.json")
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith("Basic")
    assert lan_client.get("/api/openapi.json", auth=("x", "wrong")).status_code == 401


def test_basic_auth_sets_session_cookie_usable_for_ws(lan_client: TestClient) -> None:
    r = lan_client.get("/api/openapi.json", auth=("anyone", "hunter2"))
    assert r.status_code == 200
    assert COOKIE_NAME in r.cookies
    # Cookie alone now authenticates both HTTP and the WebSocket.
    assert lan_client.get("/api/openapi.json").status_code == 200
    with lan_client.websocket_connect("/ws") as ws:
        ws.send_json({"op": "ping"})
        assert ws.receive_json() == {"op": "pong"}


def test_ws_rejected_without_session(lan_client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect) as exc, lan_client.websocket_connect("/ws") as ws:
        ws.receive_json()
    assert exc.value.code == 4401


def test_no_auth_on_loopback_without_password(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200
