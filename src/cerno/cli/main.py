# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cerno` command-line entry point. Subcommands land in P0-03 (up, dev, doctor)."""

import typer

from cerno import __version__

app = typer.Typer(
    name="cerno",
    help="Cerno — self-hosted investment research terminal.",
    no_args_is_help=True,
    add_completion=False,
)


@app.callback()
def main() -> None:
    """Cerno command-line interface."""


@app.command()
def version() -> None:
    """Print the installed Cerno version."""
    typer.echo(__version__)
