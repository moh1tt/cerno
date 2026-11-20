# SPDX-License-Identifier: AGPL-3.0-or-later
"""Install smoke test: a running Cerno serves the UI and the demo data.

    python scripts/smoke_check.py http://127.0.0.1:3000 [--timeout 120]

Stdlib only, so it runs against any install (Docker, uvx, source). Exit 0 = healthy.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from typing import Any


def get(url: str, timeout: float = 10) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - local URL
        return resp.status, resp.read().decode("utf-8", "replace")


def get_json(url: str) -> Any:
    return json.loads(get(url)[1])


def wait_healthy(base: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            body: dict[str, Any] = get_json(f"{base}/api/v1/health")["data"]
            return body
        except Exception as exc:  # not up yet
            last = exc
            time.sleep(1)
    raise SystemExit(f"FAIL: {base} not healthy after {timeout:.0f}s ({last})")


def check(ok: bool, what: str) -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:3000")
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    base = args.base.rstrip("/")

    health = wait_healthy(base, args.timeout)
    check(health["status"] == "ok", f"health ok (version {health['version']})")
    check(health["mode"] == "demo", "running on demo data")

    status, html = get(f"{base}/")
    check(status == 200 and '<div id="root">' in html, "UI index served")
    check("/src/main.tsx" not in html, "UI is the production build")
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+\.(?:js|css))"', html)
    check(bool(assets), f"UI references {len(assets)} built assets")
    for asset in assets:
        check(get(f"{base}{asset}")[0] == 200, f"asset {asset}")
    check('<div id="root">' in get(f"{base}/t/NVDA")[1], "client-side route falls back to UI")

    routes = {
        r["capability"]: r["providers"] for r in get_json(f"{base}/api/v1/capabilities")["data"]
    }
    for cap in ("quotes.snapshot", "bars.daily", "fundamentals.facts_asreported", "news.headlines"):
        check("demo" in routes.get(cap, []), f"{cap} served by demo")
    print("smoke check passed")


if __name__ == "__main__":
    sys.exit(main())
