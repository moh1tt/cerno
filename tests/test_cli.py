# SPDX-License-Identifier: AGPL-3.0-or-later
from typer.testing import CliRunner

from cerno import __version__
from cerno.cli.main import app


def test_version_command_prints_version() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__
