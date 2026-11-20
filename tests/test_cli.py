# SPDX-License-Identifier: AGPL-3.0-or-later
from typer.testing import CliRunner

from cerno import __version__
from cerno.cli.main import app

runner = CliRunner()


def test_version_command_prints_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_doctor_passes_on_fresh_install() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.stdout
    assert "Databases" in result.stdout
    assert "demo mode" in result.stdout


def test_doctor_fails_on_unsafe_config(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("CERNO_HOST", "0.0.0.0")
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "CERNO_PASSWORD" in result.stdout


def test_up_refuses_lan_without_password() -> None:
    result = runner.invoke(app, ["up", "--host", "0.0.0.0", "--no-open"])
    assert result.exit_code == 2


def test_output_never_crashes_on_unencodable_characters(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import io
    import sys

    from cerno.cli.main import _tolerant_output

    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252")  # Windows, output redirected
    monkeypatch.setattr(sys, "stdout", stream)
    _tolerant_output()
    print("Cerno → http://localhost:3000 · ✓", file=stream)
    stream.flush()
    assert raw.getvalue().startswith(b"Cerno ? http://localhost:3000")
