# SPDX-License-Identifier: AGPL-3.0-or-later
"""`cerno doctor` — environment diagnostics with a suggested fix for each problem.

Every install bug we fix should add a check here (06-roadmap, "Install reliability").
"""

from __future__ import annotations

import shutil
import socket
import sys
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pydantic import ValidationError

from cerno.app.spa import find_dist
from cerno.core.paths import DataDir
from cerno.core.settings import Settings, describe_config_error


class Status(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: Status
    detail: str
    fix: str | None = None


def check_python() -> Check:
    version = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info >= (3, 12):  # noqa: UP036 - reported for users on odd installs
        return Check("Python", Status.OK, version)
    return Check("Python", Status.FAIL, version, "Install Python 3.12+ (or use Docker).")


def load_settings() -> tuple[Settings | None, Check]:
    try:
        settings = Settings()
    except (ValidationError, ValueError) as exc:
        detail = describe_config_error(exc)
        return None, Check("Configuration", Status.FAIL, detail, "Fix the value in .env.")
    return settings, Check("Configuration", Status.OK, "settings loaded")


def check_data_dir(root: Path) -> Check:
    try:
        DataDir(root).ensure()
        with tempfile.NamedTemporaryFile(dir=root):
            pass
    except OSError as exc:
        return Check(
            "Data directory",
            Status.FAIL,
            f"{root}: {exc.strerror}",
            "Set CERNO_DATA_DIR to a writable folder.",
        )
    free_gb = shutil.disk_usage(root).free / 1e9
    if free_gb < 5:
        return Check(
            "Data directory",
            Status.WARN,
            f"{root} ({free_gb:.1f} GB free)",
            "Lite mode needs ~5 GB of free disk.",
        )
    return Check("Data directory", Status.OK, f"{root} ({free_gb:.0f} GB free)")


def check_storage(root: Path) -> Check:
    from cerno.storage import open_storage

    try:
        storage = open_storage(DataDir(root))
    except Exception as exc:
        return Check(
            "Databases",
            Status.FAIL,
            f"{type(exc).__name__}: {exc}",
            "Another Cerno may be running, or the files are corrupt; see troubleshooting docs.",
        )
    try:
        status = storage.check()
    finally:
        storage.close()
    if all(status.values()):
        return Check("Databases", Status.OK, "SQLite and DuckDB open, migrations applied")
    return Check("Databases", Status.FAIL, str(status), "Check file permissions in the data dir.")


def check_port(host: str, port: int) -> Check:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return Check(
                "Port",
                Status.WARN,
                f"{host}:{port} is in use",
                "Stop the other process, or set CERNO_PORT to a free port.",
            )
    return Check("Port", Status.OK, f"{host}:{port} is free")


def check_web(settings: Settings) -> Check:
    dist = find_dist(settings.cerno_web_dist)
    if dist:
        return Check("Web UI", Status.OK, f"built ({dist})")
    return Check(
        "Web UI",
        Status.WARN,
        "not built",
        "Run `pnpm install && pnpm build`, or use `cerno dev`.",
    )


def check_providers(settings: Settings) -> Check:
    configured = settings.configured_providers()
    if not configured:
        return Check(
            "Providers",
            Status.WARN,
            "none configured — demo mode",
            "Add a free key in .env (see .env.example) to go live.",
        )
    return Check("Providers", Status.OK, ", ".join(configured))


def check_sec_user_agent(settings: Settings) -> Check:
    if settings.sec_user_agent:
        return Check("SEC EDGAR", Status.OK, "User-Agent set")
    return Check(
        "SEC EDGAR",
        Status.WARN,
        "CERNO_SEC_USER_AGENT not set",
        'SEC requires a contact User-Agent, e.g. "Your Name you@example.com".',
    )


def check_dev_tools() -> Check:
    missing = [tool for tool in ("node", "pnpm") if shutil.which(tool) is None]
    if missing:
        return Check(
            "Dev tools",
            Status.WARN,
            f"missing: {', '.join(missing)}",
            "Only needed for `cerno dev`: install Node 22+ and run `corepack enable`.",
        )
    return Check("Dev tools", Status.OK, "node and pnpm found")


def run_checks() -> list[Check]:
    checks = [check_python()]
    settings, config_check = load_settings()
    checks.append(config_check)
    if settings is None:
        return checks
    checks.append(check_data_dir(settings.data_dir))
    if checks[-1].status is not Status.FAIL:
        checks.append(check_storage(settings.data_dir))
    checks += [
        check_port(settings.cerno_host, settings.cerno_port),
        check_web(settings),
        check_providers(settings),
        check_sec_user_agent(settings),
        check_dev_tools(),
    ]
    return checks
