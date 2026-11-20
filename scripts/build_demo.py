# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild the demo dataset in `data/demo/` deterministically.

    uv run python scripts/build_demo.py                # synthetic tables from committed SEC data
    CERNO_SEC_USER_AGENT="Name you@example.com" \\
      uv run python scripts/build_demo.py --fetch-sec  # also refresh SEC tables (network)
"""

from cerno.providers.builtin.demo.build import main

if __name__ == "__main__":
    raise SystemExit(main())
