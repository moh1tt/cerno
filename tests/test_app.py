# SPDX-License-Identifier: AGPL-3.0-or-later
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno import __version__
from cerno.app import openapi
from cerno.app.main import create_app
from tests.conftest import make_settings


def test_health_returns_envelope(client: TestClient) -> None:
    body = client.get("/api/v1/health").json()
    assert body["data"] == {
        "status": "ok",
        "version": __version__,
        "mode": "demo",
        "storage": {"sqlite": True, "duckdb": True},
        "configured_providers": [],
    }
    assert body["meta"]["missing_capabilities"] == []
    assert body["meta"]["provider"] == "cerno"


def test_health_reports_live_mode_with_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FINNHUB_API_KEY", "k")
    with TestClient(create_app(make_settings(tmp_path), serve_spa=False)) as c:
        data = c.get("/api/v1/health").json()["data"]
    assert data["mode"] == "live"
    assert data["configured_providers"] == ["finnhub"]


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text("<html>spa</html>")
    (d / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    return d


def spa_client(tmp_path: Path, dist: Path | None) -> TestClient:
    return TestClient(create_app(make_settings(tmp_path, cerno_web_dist=dist)))


def test_spa_serves_assets_and_falls_back_to_index(tmp_path: Path, dist: Path) -> None:
    with spa_client(tmp_path, dist) as c:
        asset = c.get("/assets/app.js")
        assert asset.text == "console.log(1)"
        assert "immutable" in asset.headers["cache-control"]
        for route in ("/", "/t/AAPL", "/markets/sectors"):
            r = c.get(route)
            assert r.status_code == 200
            assert r.text == "<html>spa</html>"
        # API paths are never swallowed by the SPA fallback.
        assert c.get("/api/v1/nope").status_code == 404
        # The health route still works with the SPA mounted.
        assert c.get("/api/v1/health").status_code == 200


def test_spa_blocks_path_traversal(tmp_path: Path, dist: Path) -> None:
    with spa_client(tmp_path, dist) as c:
        r = c.get("/..%2Fsecret.txt")
        assert "nope" not in r.text


def test_missing_build_shows_help_page(tmp_path: Path) -> None:
    with spa_client(tmp_path, tmp_path / "not-built") as c:
        r = c.get("/")
    assert r.status_code == 200
    assert "pnpm build" in r.text


def test_openapi_export(tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    assert openapi.main([str(out)]) == 0
    schema = json.loads(out.read_text())
    assert "/api/v1/health" in schema["paths"]
    assert schema["info"]["version"] == "0.0.0"


def test_capabilities_endpoint_reports_missing(client: TestClient) -> None:
    body = client.get("/api/v1/capabilities").json()
    routes = {r["capability"]: r["providers"] for r in body["data"]}
    assert len(routes) == 31
    assert routes["reference.identifiers"] == ["openfigi"]  # keyless, on by default
    assert routes["bars.daily"] == ["demo"]  # zero-config: the bundled demo provider
    assert routes["filings.document"] == []  # sec_edgar needs CERNO_SEC_USER_AGENT
    missing = body["meta"]["missing_capabilities"]
    assert "filings.document" in missing and "bars.daily" not in missing
    assert routes["filings.latest"] == [] and "filings.latest" in missing  # SEC only
