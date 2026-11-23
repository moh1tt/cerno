# SPDX-License-Identifier: AGPL-3.0-or-later
"""Provider settings API (M1 §4): list, test, save, disable, clear, routing order."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

import cerno.providers
from cerno.app.main import create_app
from cerno.core.settings import Settings
from cerno.plugin_sdk import Capability, CapabilitySpec, Health, Provider, Window
from cerno.providers.router import Outcome, ProviderFailure
from tests.providers.fakes import ScriptedProvider

GOOD = "good-key-123"


class KeyFeedConfig(BaseModel):
    api_key: SecretStr
    feed: str = "iex"


class Keyed(Provider):
    id = "keyed"
    display_name = "Keyed"
    homepage = "https://example.com"
    signup_url = "https://example.com/signup"
    config_schema = KeyFeedConfig
    capabilities: ClassVar[dict[Capability, CapabilitySpec]] = {
        Capability.BARS_DAILY: CapabilitySpec(quality=10),
        Capability.NEWS_HEADLINES: CapabilitySpec(quality=10),
    }

    async def healthcheck(self) -> Health:
        assert isinstance(self.config, KeyFeedConfig)
        if self.config.api_key.get_secret_value() != GOOD:
            return Health(ok=False, message="Keyed rejected the API key")
        return Health(ok=True, latency_ms=12.0, plan="free", message="Key accepted")


class EnvOnly(ScriptedProvider):
    id = "envonly"


@pytest.fixture
def api(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ENVONLY_API_KEY", "from-env")
    monkeypatch.setattr(cerno.providers, "discover", lambda: {"keyed": Keyed, "envonly": EnvOnly})
    with TestClient(create_app(settings, serve_spa=False)) as client:
        yield client


def providers(api: TestClient) -> dict[str, Any]:
    r = api.get("/api/v1/providers")
    assert r.status_code == 200
    return {p["id"]: p for p in r.json()["data"]}


def test_list_reports_sources_without_secret_values(api: TestClient) -> None:
    listed = providers(api)
    env = listed["envonly"]
    assert env["state"] == "ready" and env["circuit"] == "closed"
    assert [(b["window"], b["limit"], b["used"]) for b in env["budget"]] == [("minute", 100, 0)]
    assert env["rate_limits"] == [{"calls": 100, "window": "minute"}]
    assert env["fields"] == [{"name": "api_key", "env_var": "ENVONLY_API_KEY", "secret": True,
                              "required": True, "source": "env", "value": None}]  # fmt: skip
    keyed = listed["keyed"]
    assert keyed["state"] == "missing_config" and keyed["budget"] == []
    assert keyed["rate_limits"] == []  # declared limits show even before a key is saved
    assert {f["name"]: f["source"] for f in keyed["fields"]} == {"api_key": "none", "feed": "none"}
    assert "from-env" not in api.get("/api/v1/providers").text


def test_test_button_does_not_save(api: TestClient) -> None:
    bad = api.post("/api/v1/providers/keyed/test", json={"values": {"api_key": "nope"}})
    assert bad.status_code == 200 and bad.json()["ok"] is False
    good = api.post("/api/v1/providers/keyed/test", json={"values": {"api_key": f"  {GOOD} "}})
    assert good.json() == {**good.json(), "ok": True, "plan": "free", "latency_ms": 12.0}
    keyed = providers(api)["keyed"]
    assert keyed["state"] == "missing_config" and keyed["last_test"]["ok"] is True
    missing = api.post("/api/v1/providers/keyed/test", json={})
    assert missing.json()["ok"] is False and "KEYED_API_KEY" in missing.json()["message"]


def test_save_enables_provider_and_survives_restart(api: TestClient, settings: Settings) -> None:
    r = api.put("/api/v1/providers/keyed/config", json={"values": {"api_key": GOOD, "feed": "sip"}})
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "ready" and GOOD not in r.text
    assert {f["name"]: (f["source"], f["value"]) for f in body["fields"]} == {
        "api_key": ("saved", None), "feed": ("saved", "sip")}  # fmt: skip
    assert "keyed" in api.get("/api/v1/health").json()["data"]["configured_providers"]
    chain = api.get("/api/v1/capabilities").json()["data"]
    assert "keyed" in next(c for c in chain if c["capability"] == "bars.daily")["providers"]

    with TestClient(create_app(settings, serve_spa=False)) as again:
        assert providers(again)["keyed"]["state"] == "ready"


def test_disable_clear_and_env_managed(api: TestClient) -> None:
    api.put("/api/v1/providers/keyed/config", json={"values": {"api_key": GOOD}})
    off = api.put("/api/v1/providers/keyed/config", json={"enabled": False}).json()
    assert off["state"] == "disabled" and off["enabled"] is False
    on = api.put("/api/v1/providers/keyed/config", json={"enabled": True}).json()
    assert on["state"] == "ready"
    cleared = api.delete(
        "/api/v1/providers/keyed/config", headers={"content-type": "application/json"}
    )
    assert cleared.json()["state"] == "missing_config"

    managed = api.put("/api/v1/providers/envonly/config", json={"values": {"api_key": "x"}})
    assert managed.status_code == 409 and "ENVONLY_API_KEY" in managed.json()["detail"]


def test_validation_and_csrf_guard(api: TestClient) -> None:
    assert api.put("/api/v1/providers/nope/config", json={}).status_code == 404
    unknown = api.put("/api/v1/providers/keyed/config", json={"values": {"token": "x"}})
    assert unknown.status_code == 422
    long = api.post("/api/v1/providers/keyed/test", json={"values": {"api_key": "x" * 600}})
    assert long.status_code == 422
    form = api.post("/api/v1/providers/keyed/test", content="values=1",
                    headers={"content-type": "text/plain"})  # fmt: skip
    assert form.status_code == 415


def test_capability_priority(api: TestClient) -> None:
    api.put("/api/v1/providers/keyed/config", json={"values": {"api_key": GOOD}})
    url = "/api/v1/capabilities/bars.daily/priority"
    assert api.put(url, json={"providers": ["keyed", "envonly"]}).json() == ["keyed", "envonly"]
    assert api.put(url, json={"providers": ["envonly"]}).json() == ["envonly", "keyed"]
    assert api.put(url, json={"providers": []}).json() == ["envonly", "keyed"]  # by quality
    bad = api.put("/api/v1/capabilities/news.headlines/priority", json={"providers": ["envonly"]})
    assert bad.status_code == 422
    assert api.put("/api/v1/capabilities/nope/priority", json={"providers": []}).status_code == 404


def test_health_reflects_state_failures_tests_and_budgets(api: TestClient) -> None:
    listed = providers(api)
    assert listed["keyed"]["health"] == "off"  # no key
    assert listed["envonly"]["health"] == "healthy"
    assert listed["envonly"]["last_error"] is None

    layer = api.app.state.providers  # type: ignore[attr-defined]
    layer.router.last_failure["envonly"] = ProviderFailure(
        datetime.now(UTC), Outcome.TIMEOUT, "No answer from Scripted in time"
    )
    env = providers(api)["envonly"]
    assert env["health"] == "degraded"
    assert env["last_error"]["message"] == "No answer from Scripted in time"
    assert env["last_error"]["outcome"] == "timeout"

    assert api.post("/api/v1/providers/envonly/test", json={}).json()["ok"] is True
    assert providers(api)["envonly"]["health"] == "healthy"  # a passing test clears it

    layer.router.budgets.exhaust("envonly", Window.MINUTE)
    assert providers(api)["envonly"]["health"] == "rate_limited"

    api.put("/api/v1/providers/envonly/config", json={"enabled": False})
    assert providers(api)["envonly"]["health"] == "off"


def test_capabilities_list_every_candidate_in_routing_order(api: TestClient) -> None:
    routes = {r["capability"]: r for r in api.get("/api/v1/capabilities").json()["data"]}
    bars = routes["bars.daily"]
    assert bars["custom"] is False
    ids = [c["id"] for c in bars["candidates"]]
    assert set(ids) >= {"keyed", "envonly"}
    configured = {c["id"]: c["configured"] for c in bars["candidates"]}
    assert configured["keyed"] is False and configured["envonly"] is True
    assert bars["providers"] == [i for i in ids if configured[i]]

    api.put("/api/v1/capabilities/bars.daily/priority", json={"providers": ["keyed", "envonly"]})
    bars = {r["capability"]: r for r in api.get("/api/v1/capabilities").json()["data"]}[
        "bars.daily"
    ]
    assert bars["custom"] is True
    assert [c["id"] for c in bars["candidates"]][:2] == ["keyed", "envonly"]
