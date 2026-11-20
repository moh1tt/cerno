# SPDX-License-Identifier: AGPL-3.0-or-later
"""Encrypted key storage (MD-7): SecretBox, ProviderConfigStore, registry merge."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet

from cerno.core import secrets
from cerno.core.paths import DataDir
from cerno.core.secrets import SecretBox, SecretsUnavailableError
from cerno.plugin_sdk import Capability, ProviderContext
from cerno.providers.config_store import ProviderConfigStore, StoredProvider
from cerno.providers.registry import ProviderRegistry, ProviderState
from cerno.storage import open_storage
from tests.providers.fakes import scripted


def test_key_file_fallback_is_owner_only_and_stable(tmp_path: Path) -> None:
    data = DataDir(tmp_path / "d")
    box = SecretBox.open(data, use_keyring=False)
    assert box.source == "file"
    key_file = data.root / secrets.KEY_FILE
    if sys.platform != "win32":
        assert (os.stat(key_file).st_mode & 0o777) == 0o600
    blob = box.encrypt({"FINNHUB_API_KEY": "abc"})
    assert b"abc" not in blob
    again = SecretBox.open(data, use_keyring=True)  # an existing key file always wins
    assert again.source == "file" and again.decrypt(blob) == {"FINNHUB_API_KEY": "abc"}


def test_keyring_used_when_available(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault: dict[str, str] = {}
    monkeypatch.setattr(secrets, "_from_keyring", vault.get)
    monkeypatch.setattr(secrets, "_to_keyring", lambda a, k: vault.__setitem__(a, k) is None)
    data = DataDir(tmp_path / "d")
    first = SecretBox.open(data)
    assert first.source == "keyring" and not (data.root / secrets.KEY_FILE).exists()
    blob = first.encrypt({"X": "1"})
    assert SecretBox.open(data).decrypt(blob) == {"X": "1"}


def test_broken_keyring_falls_back_to_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import keyring

    def boom(*_a: Any) -> None:
        raise RuntimeError("no D-Bus")

    monkeypatch.setattr(keyring, "get_password", boom)
    monkeypatch.setattr(keyring, "set_password", boom)
    assert SecretBox.open(DataDir(tmp_path / "d")).source == "file"


def test_wrong_key_is_reported_not_crashed(tmp_path: Path) -> None:
    blob = SecretBox(Fernet(Fernet.generate_key()), "file").encrypt({"A": "b"})
    with pytest.raises(SecretsUnavailableError):
        SecretBox(Fernet(Fernet.generate_key()), "file").decrypt(blob)


def make_store(tmp_path: Path) -> ProviderConfigStore:
    storage = open_storage(DataDir(tmp_path / "d"))
    return ProviderConfigStore(
        storage.sessions, lambda: SecretBox.open(storage.data_dir, use_keyring=False)
    )


def test_store_values_enabled_and_priorities(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert store.get("fmp") == StoredProvider()
    store.save_values("alpaca", {"ALPACA_API_KEY_ID": "id", "ALPACA_API_SECRET_KEY": "s"})
    store.save_values("alpaca", {"ALPACA_API_SECRET_KEY": None})  # remove one, keep the other
    store.set_enabled("alpaca", False)
    entry = store.get("alpaca")
    assert entry.values == {"ALPACA_API_KEY_ID": "id"} and entry.enabled is False
    store.clear("alpaca")
    assert store.get("alpaca").values == {}

    store.set_priority(Capability.BARS_DAILY, ["tiingo", "fmp"])
    store.set_priority(Capability.NEWS_HEADLINES, ["fmp"])
    store.set_priority(Capability.NEWS_HEADLINES, [])
    assert store.priorities() == {Capability.BARS_DAILY: ["tiingo", "fmp"]}


def test_store_marks_undecryptable_rows(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.save_values("fmp", {"FMP_API_KEY": "k"})
    (tmp_path / "d" / secrets.KEY_FILE).unlink()  # encryption key lost
    fresh = make_store(tmp_path)
    assert fresh.get("fmp").unreadable


def registry(stored: dict[str, StoredProvider], environ: dict[str, str]) -> ProviderRegistry:
    return ProviderRegistry([scripted("pa"), scripted("pb")], environ,
                            ProviderContext(http=httpx.AsyncClient()), stored)  # fmt: skip


async def test_registry_merges_env_over_saved_and_reconfigures() -> None:
    reg = registry({"pa": StoredProvider(values={"PA_API_KEY": "saved"}),
                    "pb": StoredProvider(enabled=False, values={"PB_API_KEY": "x"})},
                   {"PB_API_KEY": "env"})  # fmt: skip
    assert reg.statuses["pa"].state is ProviderState.READY
    assert reg.statuses["pb"].state is ProviderState.DISABLED and "pb" not in reg.instances
    assert reg.env_managed("pb") == {"PB_API_KEY"} and reg.env_managed("pa") == set()

    await reg.reconfigure("pb", StoredProvider())
    assert "pb" in reg.instances
    await reg.reconfigure("pa", StoredProvider(unreadable=True))
    assert reg.statuses["pa"].state is ProviderState.UNREADABLE and "pa" not in reg.instances
