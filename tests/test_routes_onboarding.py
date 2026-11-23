# SPDX-License-Identifier: AGPL-3.0-or-later
"""First-run state API used by the welcome screen and setup wizard (§5.9)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.starter_lists import STARTER_LISTS
from tests.conftest import make_settings


def test_fresh_install_is_new_and_offers_starter_lists(client: TestClient) -> None:
    body = client.get("/api/v1/onboarding").json()
    data = body["data"]
    assert data["status"] == "new"
    assert data["preset"] is None
    assert data["starter_lists"] == [] and data["tickers"] == []
    assert [s["id"] for s in data["available_lists"]] == [s.id for s in STARTER_LISTS]
    assert all(s["tickers"] for s in data["available_lists"])


def test_partial_updates_merge_and_normalise(client: TestClient) -> None:
    r = client.put("/api/v1/onboarding", json={"status": "demo"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "demo"

    r = client.put(
        "/api/v1/onboarding",
        json={
            "preset": "starter",
            "starter_lists": ["ai_supply_chain", "ai_supply_chain"],
            "tickers": [" aapl", "brk.b", "AAPL", ""],
        },
    )
    data = r.json()["data"]
    assert data["status"] == "demo"  # kept
    assert data["preset"] == "starter"
    assert data["starter_lists"] == ["ai_supply_chain"]
    assert data["tickers"] == ["AAPL", "BRK.B"]
    assert data["updated_at"] is not None

    # null status is ignored; null preset clears it
    data = client.put("/api/v1/onboarding", json={"status": None, "preset": None}).json()["data"]
    assert data["status"] == "demo" and data["preset"] is None


def test_rejects_bad_input(client: TestClient) -> None:
    assert client.put("/api/v1/onboarding", json={"status": "later"}).status_code == 422
    assert client.put("/api/v1/onboarding", json={"starter_lists": ["nope"]}).status_code == 422
    r = client.put("/api/v1/onboarding", json={"tickers": ["AAPL", "<script>"]})
    assert r.status_code == 422 and "<SCRIPT>" in r.json()["detail"]
    too_many = [f"T{i}" for i in range(501)]
    assert client.put("/api/v1/onboarding", json={"tickers": too_many}).status_code == 422


def test_requires_json(client: TestClient) -> None:
    r = client.put("/api/v1/onboarding", content="status=done",
                   headers={"content-type": "application/x-www-form-urlencoded"})  # fmt: skip
    assert r.status_code == 415


def test_state_survives_restart(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings, serve_spa=False)) as c:
        c.put("/api/v1/onboarding", json={"status": "done", "tickers": ["NVDA"]})
    with TestClient(create_app(settings, serve_spa=False)) as c:
        data = c.get("/api/v1/onboarding").json()["data"]
    assert data["status"] == "done" and data["tickers"] == ["NVDA"]
