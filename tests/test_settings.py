# SPDX-License-Identifier: AGPL-3.0-or-later
from pathlib import Path

import pytest
from pydantic import SecretStr

from cerno.core.settings import Settings, is_loopback
from tests.conftest import make_settings


def test_defaults_are_local_and_keyless(tmp_path: Path) -> None:
    s = make_settings(tmp_path)
    assert s.cerno_host == "127.0.0.1"
    assert s.cerno_port == 3000
    assert s.password is None
    assert s.configured_providers() == []


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "my-server"])
def test_non_loopback_host_requires_password(tmp_path: Path, host: str) -> None:
    with pytest.raises(ValueError, match="CERNO_PASSWORD"):
        make_settings(tmp_path, cerno_host=host)
    assert make_settings(tmp_path, cerno_host=host, cerno_password="s3cret").password == "s3cret"


def test_container_may_listen_on_all_interfaces(tmp_path: Path) -> None:
    # In Docker the published port decides exposure (compose publishes on 127.0.0.1).
    s = make_settings(tmp_path, cerno_host="0.0.0.0", cerno_container=True)
    assert s.password is None


def test_data_dir_tolerates_chmod_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerno.core.paths import DataDir

    def refuse(self: Path, mode: int) -> None:
        raise PermissionError("bind mount")

    monkeypatch.setattr(Path, "chmod", refuse)
    assert (DataDir(tmp_path / "d").ensure().root / "logs").is_dir()


def test_empty_password_counts_as_unset(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="CERNO_PASSWORD"):
        make_settings(tmp_path, cerno_host="0.0.0.0", cerno_password="")


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("127.0.0.2", True),
        ("0.0.0.0", False),
        ("10.0.0.1", False),
        ("example", False),
    ],
)
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected


def test_keys_are_secret_and_providers_reported_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FINNHUB_API_KEY", "fh-key-123")
    monkeypatch.setenv("ALPACA_API_KEY_ID", "id-only")  # secret missing → not configured
    monkeypatch.setenv("CERNO_SEC_USER_AGENT", "Test test@example.com")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert isinstance(s.finnhub_api_key, SecretStr)
    assert "fh-key-123" not in repr(s)
    assert s.configured_providers() == ["sec_edgar", "finnhub"]


def test_reads_dotenv_file(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("CERNO_PORT=4321\nFRED_API_KEY=abc\n")
    s = Settings(_env_file=env)  # type: ignore[call-arg]
    assert s.cerno_port == 4321
    assert "fred" in s.configured_providers()
