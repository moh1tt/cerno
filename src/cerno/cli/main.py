# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cerno` command-line entry point."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from cerno import __version__
from cerno.cli.doctor import Status, run_checks
from cerno.core.settings import Settings, describe_config_error

app = typer.Typer(
    name="cerno",
    help="Cerno — self-hosted investment research terminal.",
    no_args_is_help=True,
    add_completion=False,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEV_API_PORT = 8000
DEV_WEB_PORT = 5173


def _load_settings(**overrides: object) -> Settings:
    try:
        return Settings(**{k: v for k, v in overrides.items() if v is not None})  # type: ignore[arg-type]
    except (ValidationError, ValueError) as exc:
        typer.secho(
            f"Configuration error: {describe_config_error(exc)}", fg=typer.colors.RED, err=True
        )
        raise typer.Exit(2) from exc


def _open_when_ready(url: str, health_url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1):  # noqa: S310 - local URL
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.3)


def _tolerant_output() -> None:
    """Never crash on a character the console/log encoding can't show (e.g. cp1252 on
    Windows when output is redirected): print a replacement character instead."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")


@app.callback()
def main() -> None:
    """Cerno command-line interface."""
    _tolerant_output()


@app.command()
def version() -> None:
    """Print the installed Cerno version."""
    typer.echo(__version__)


@app.command()
def up(
    host: Annotated[str | None, typer.Option(help="Bind address (env: CERNO_HOST).")] = None,
    port: Annotated[int | None, typer.Option(help="Port (env: CERNO_PORT).")] = None,
    data_dir: Annotated[
        Path | None, typer.Option(help="Data directory (env: CERNO_DATA_DIR).")
    ] = None,
    open_browser: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Start Cerno and open it in the browser."""
    import uvicorn

    from cerno.app.main import create_app

    settings = _load_settings(cerno_host=host, cerno_port=port, cerno_data_dir=data_dir)
    loopback = settings.cerno_host in {"127.0.0.1", "::1"} or settings.cerno_container
    shown_host = "localhost" if loopback else settings.cerno_host
    url = f"http://{shown_host}:{settings.cerno_port}"
    typer.secho(f"Cerno {__version__} → {url}", fg=typer.colors.GREEN, bold=True)
    typer.echo(f"Data: {settings.data_dir}   (Ctrl+C to stop)")
    if open_browser:
        health = f"http://127.0.0.1:{settings.cerno_port}/api/v1/health"
        threading.Thread(target=_open_when_ready, args=(url, health), daemon=True).start()
    uvicorn.run(
        create_app(settings),
        host=settings.cerno_host,
        port=settings.cerno_port,
        log_level="info",
        proxy_headers=False,
    )


@app.command()
def dev() -> None:
    """Run the API with auto-reload (:8000) and the Vite dev server with HMR (:5173)."""
    web_dir = REPO_ROOT / "web"
    if not (web_dir / "package.json").is_file():
        typer.secho("`cerno dev` needs a source checkout of the repo.", fg=typer.colors.RED)
        raise typer.Exit(2)
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        typer.secho("pnpm not found — run `corepack enable`.", fg=typer.colors.RED)
        raise typer.Exit(2)
    _load_settings()  # fail fast on bad config

    typer.secho(
        f"API http://localhost:{DEV_API_PORT}  ·  UI http://localhost:{DEV_WEB_PORT}",
        fg=typer.colors.GREEN,
        bold=True,
    )
    web = subprocess.Popen([pnpm, "-C", str(web_dir), "dev"])  # noqa: S603 - fixed argv
    api_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "cerno.app.main:create_app_from_env",
        "--factory",
        "--reload",
        "--reload-dir",
        str(REPO_ROOT / "src"),
        "--host",
        "127.0.0.1",
        "--port",
        str(DEV_API_PORT),
    ]
    api = subprocess.Popen(api_cmd, env=os.environ.copy())  # noqa: S603 - fixed argv
    try:
        while web.poll() is None and api.poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (web, api):
            if proc.poll() is None:
                proc.terminate()
        for proc in (web, api):
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


_SYMBOL = {
    Status.OK: ("✓", typer.colors.GREEN),
    Status.WARN: ("!", typer.colors.YELLOW),
    Status.FAIL: ("✗", typer.colors.RED),
}


@app.command()
def notebook(
    data_dir: Annotated[
        Path | None, typer.Option(help="Cerno data directory (env: CERNO_DATA_DIR).")
    ] = None,
    port: Annotated[int, typer.Option(help="Jupyter port.")] = 8888,
) -> None:
    """Open Jupyter Lab with a Cerno client pre-configured.

    Requires `pip install jupyterlab` (not included by default).
    The ``CERNO_DATA_DIR`` environment variable is forwarded so notebooks can
    call ``from cerno.storage import open_storage`` without extra config.
    """
    if shutil.which("jupyter") is None:
        typer.secho(
            "jupyter not found. Install it with: pip install jupyterlab",
            fg=typer.colors.RED,
        )
        raise typer.Exit(2)

    settings = _load_settings(cerno_data_dir=data_dir)
    env = os.environ.copy()
    env["CERNO_DATA_DIR"] = str(settings.data_dir)

    _write_notebook_startup(settings.data_dir)

    typer.secho(
        f"Jupyter Lab → http://localhost:{port}  (data: {settings.data_dir})",
        fg=typer.colors.GREEN,
        bold=True,
    )
    typer.echo("A `cerno_client.py` startup file has been placed in your notebook dir.")
    typer.echo("Import it in a cell: from cerno_client import duck, storage")

    jupyter = shutil.which("jupyter") or "jupyter"
    import contextlib
    with contextlib.suppress(KeyboardInterrupt):
        subprocess.run(  # noqa: S603 - full path resolved by shutil.which above
            [jupyter, "lab", f"--port={port}", "--ip=127.0.0.1"],
            env=env,
            check=False,
        )


def _write_notebook_startup(data_dir: Path) -> Path | None:
    """Write a cerno_client.py helper into the current directory."""
    target = Path.cwd() / "cerno_client.py"
    data_dir_repr = repr(str(data_dir))
    lines = [
        "# Auto-generated by `cerno notebook`. Re-run to refresh.",
        "import os",
        f"os.environ.setdefault('CERNO_DATA_DIR', {data_dir_repr})",
        "",
        "from cerno.core.paths import DataDir",
        "from cerno.storage import open_storage",
        "",
        f"storage = open_storage(DataDir({data_dir_repr}))",
        "duck = storage.duck",
        "",
        f"print('Cerno storage connected - data_dir={data_dir_repr}')",
        "print('Available: storage, duck')",
        "print('Example: duck.cursor().execute(\"SHOW TABLES\").fetchall()')",
    ]
    content = "\n".join(lines) + "\n"
    try:
        target.write_text(content, encoding="utf-8")
        return target
    except OSError:
        return None


@app.command()
def doctor() -> None:
    """Check the environment and print fixes for anything wrong."""
    checks = run_checks()
    width = max(len(c.name) for c in checks)
    for check in checks:
        symbol, color = _SYMBOL[check.status]
        typer.secho(f" {symbol} {check.name:<{width}}  {check.detail}", fg=color)
        if check.fix and check.status is not Status.OK:
            typer.echo(f"   {'':<{width}}  → {check.fix}")
    failed = sum(c.status is Status.FAIL for c in checks)
    warned = sum(c.status is Status.WARN for c in checks)
    typer.echo(f"\n{len(checks)} checks · {failed} failed · {warned} warnings")
    if failed:
        raise typer.Exit(1)


@app.command("demo-init")
def demo_init(
    data_dir: Annotated[
        Path | None, typer.Option(help="Data directory (env: CERNO_DATA_DIR).")
    ] = None,
    timeout: Annotated[int, typer.Option(help="Max seconds to wait per job.")] = 600,
) -> None:
    """Pre-seed demo databases for a hosted deployment.

    Opens storage, runs the full ingestion pipeline against the bundled demo dataset
    (no network calls), and exits. Use this in a Docker build stage so the resulting
    SQLite + DuckDB files can be baked into the runtime image.

    Runs: universe → bars → fundamentals → factors → breadth → screener.
    """
    import asyncio

    settings = _load_settings(cerno_data_dir=data_dir, cerno_demo=True)
    typer.secho(
        f"Cerno demo-init  data_dir={settings.data_dir}", fg=typer.colors.GREEN, bold=True
    )

    async def _run() -> None:
        from cerno.core.paths import DataDir
        from cerno.jobs.builtin import (
            backfill_factors,
            classify_issuers,
            compute_breadth,
            compute_factor_returns,
            compute_factors,
            identify_securities,
            refresh_screener,
            sync_bars_daily,
            sync_fundamentals,
            sync_universe,
        )
        from cerno.jobs.tracker import JobTracker
        from cerno.providers import build_provider_layer
        from cerno.storage import open_storage

        storage = open_storage(DataDir(settings.data_dir))
        layer = build_provider_layer(storage, use_keyring=False)
        tracker = JobTracker()

        sequence = [
            sync_universe(layer, storage),
            classify_issuers(layer, storage),
            identify_securities(layer, storage),
            sync_bars_daily(layer, storage),
            sync_fundamentals(layer, storage),
            compute_factors(storage),
            backfill_factors(storage),
            compute_breadth(storage),
            compute_factor_returns(storage),
            refresh_screener(storage),
        ]

        for defn in sequence:
            tracker.register(defn)
            typer.echo(f"  → {defn.label} …")
            info = await asyncio.wait_for(tracker.launch(defn), timeout=timeout)
            # Wait for the job to finish (launch is non-blocking)
            while not info.state.finished:
                await asyncio.sleep(1)
                info = tracker.latest(defn.kind) or info
            if info.state.name == "FAILED":
                typer.secho(f"     FAILED: {info.message}", fg=typer.colors.YELLOW, err=True)
            else:
                typer.secho(f"     ok  ({info.message})", fg=typer.colors.GREEN)

        await tracker.aclose()
        await layer.aclose()
        storage.close()

    asyncio.run(_run())
    typer.secho("demo-init complete.", fg=typer.colors.GREEN, bold=True)
