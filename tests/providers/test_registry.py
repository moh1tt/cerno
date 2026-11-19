# SPDX-License-Identifier: AGPL-3.0-or-later
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, Field, SecretStr

from cerno.plugin_sdk import ProviderContext
from cerno.providers import registry as reg
from cerno.providers.registry import ProviderRegistry, ProviderState, load_config, load_environ
from tests.providers.fakes import scripted


class AliasConfig(BaseModel):
    user_agent: str = Field(validation_alias="CERNO_SEC_USER_AGENT")
    region: str = "us"


AliasProvider = scripted("aliased", config_schema=AliasConfig)
KeyProvider = scripted("keyed")


def test_config_from_conventional_env_name() -> None:
    config, status = load_config(KeyProvider, {"KEYED_API_KEY": "abc"})
    assert status.state is ProviderState.READY
    assert config is not None
    assert config.api_key.get_secret_value() == "abc"  # type: ignore[attr-defined]


def test_config_from_alias_and_defaults() -> None:
    config, status = load_config(AliasProvider, {"CERNO_SEC_USER_AGENT": "Me me@example.com"})
    assert status.state is ProviderState.READY
    assert config == AliasConfig(CERNO_SEC_USER_AGENT="Me me@example.com")


def test_missing_config_lists_env_var_names_only() -> None:
    _, status = load_config(KeyProvider, {})
    assert status.state is ProviderState.MISSING_CONFIG
    assert status.missing == ("KEYED_API_KEY",)


def test_invalid_config_reports_field_not_value() -> None:
    class Strict(BaseModel):
        api_key: SecretStr = Field(min_length=10)

    _, status = load_config(scripted("strict", config_schema=Strict), {"STRICT_API_KEY": "short"})
    assert status.state is ProviderState.INVALID_CONFIG
    assert status.error == "invalid value for: api_key"
    assert "short" not in str(status)


def test_env_vars_override_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("KEYED_API_KEY=from-file\nOTHER=1\n")
    monkeypatch.setenv("KEYED_API_KEY", "from-env")
    environ = load_environ(env_file)
    assert environ["KEYED_API_KEY"] == "from-env"
    assert environ["OTHER"] == "1"


def test_registry_instantiates_only_configured_providers() -> None:
    ctx = ProviderContext(http=httpx.AsyncClient())
    registry = ProviderRegistry(
        [KeyProvider, AliasProvider], {"KEYED_API_KEY": "s3cr3t-value"}, ctx
    )
    assert set(registry.instances) == {"keyed"}
    assert registry.statuses["aliased"].state is ProviderState.MISSING_CONFIG
    assert "s3cr3t-value" not in repr(registry.instances["keyed"])


def test_discover_skips_broken_and_duplicate_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    good = scripted("good")
    duplicate = scripted("good")
    loaded = {"good": good, "dup": duplicate, "notprovider": object, "bad": None}

    def fake_entry_points(group: str) -> list[Any]:
        assert group == "cerno.providers"
        eps = []
        for name in loaded:
            ep = EntryPoint(name=name, value=f"pkg:{name}", group=group)
            eps.append(ep)
        return eps

    def fake_load(self: EntryPoint) -> object:
        if self.name == "bad":
            raise ImportError("boom")
        return loaded[self.name]

    monkeypatch.setattr(reg, "entry_points", fake_entry_points)
    monkeypatch.setattr(EntryPoint, "load", fake_load)
    assert reg.discover() == {"good": good}


@pytest.mark.parametrize("bad_id", ["", "A", "has-dash", "1abc", "x" * 40])
def test_invalid_ids_rejected(bad_id: str) -> None:
    with pytest.raises(TypeError):
        reg.validate_provider_class(scripted("tmp", id=bad_id))
