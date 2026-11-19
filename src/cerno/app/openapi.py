# SPDX-License-Identifier: AGPL-3.0-or-later
"""Write the OpenAPI schema to a file without starting the server.

uv run python -m cerno.app.openapi web/src/lib/api/openapi.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from cerno.app.main import create_app
from cerno.core.settings import Settings


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m cerno.app.openapi <output.json>", file=sys.stderr)
        return 2
    schema = create_app(Settings(_env_file=None), serve_spa=False).openapi()  # type: ignore[call-arg]
    schema["info"]["version"] = "0.0.0"  # keep the generated client stable across releases
    Path(argv[0]).write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
