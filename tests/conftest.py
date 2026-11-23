# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.settings import PROVIDER_KEY_FIELDS, Settings


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep tests independent of the developer's env vars, .env file and ~/.cerno."""
    for name in list(os.environ):
        if name.startswith("CERNO_") and name != "CERNO_RECORD":  # keep cassette re-recording
            monkeypatch.delenv(name)
    for fields in PROVIDER_KEY_FIELDS.values():
        for field in fields:
            monkeypatch.delenv(field.upper(), raising=False)
    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.setenv("CERNO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CERNO_KEYRING", "0")  # never touch the developer's OS keychain


def make_settings(tmp_path: Path, **kwargs: object) -> Settings:
    return Settings(_env_file=None, cerno_data_dir=tmp_path / "data", **kwargs)  # type: ignore[call-arg, arg-type]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings, serve_spa=False)) as test_client:
        yield test_client
