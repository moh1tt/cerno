# SPDX-License-Identifier: AGPL-3.0-or-later
"""Write vcrpy cassettes and WebSocket frame files from synthetic payloads.

Vendor fixtures are hand-made in each API's documented shape with invented values:
recorded vendor responses must not be redistributed (CLAUDE.md rule 13). To check a
plugin against the live API, re-record locally with your own key (`CERNO_RECORD=1`)
and discard the result instead of committing it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import yaml

ROOT = Path(__file__).parents[1] / "cassettes"


def interaction(
    url: str,
    params: dict[str, Any],
    body: Any,
    status: int = 200,
    *,
    method: str = "GET",
    request_body: Any = None,
) -> dict[str, Any]:
    query = urlencode(params)
    return {
        "request": {
            "body": "" if request_body is None else json.dumps(request_body, separators=(",", ":")),
            "headers": {},
            "method": method,
            "uri": f"{url}?{query}" if query else url,
        },
        "response": {
            "body": {"string": json.dumps(body, separators=(",", ":"))},
            "headers": {"content-type": ["application/json; charset=utf-8"]},
            "status": {"code": status, "message": "OK" if status == 200 else "Error"},
        },
    }


def write_cassette(provider: str, name: str, interactions: list[dict[str, Any]]) -> None:
    path = ROOT / provider / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"interactions": interactions, "version": 1}
    path.write_text(yaml.safe_dump(doc, sort_keys=False, width=100), encoding="utf-8")


def write_frames(provider: str, name: str, frames: list[Any]) -> None:
    path = ROOT / provider / f"{name}.ws.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"recv": json.dumps(f, separators=(",", ":"))}) for f in frames]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
