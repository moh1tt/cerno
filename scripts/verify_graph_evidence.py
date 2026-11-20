# SPDX-License-Identifier: AGPL-3.0-or-later
"""Re-read every evidence document of a graph dataset and check each quote is verbatim.

    CERNO_SEC_USER_AGENT="Your Name you@example.com" \\
      uv run python scripts/verify_graph_evidence.py data/demo/graph

Network access; uses the sec_edgar plugin (10 req/s, HTML → text).
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import httpx

from cerno.graph.dataset import load_dataset, verify_evidence
from cerno.plugin_sdk import ProviderContext
from cerno.plugin_sdk.schemas import FilingDocumentRequest
from cerno.providers.builtin.sec_edgar import SecEdgarConfig, SecEdgarProvider


async def main(root: Path) -> int:
    user_agent = os.environ.get("CERNO_SEC_USER_AGENT")
    if not user_agent:
        print('set CERNO_SEC_USER_AGENT="Your Name you@example.com"', file=sys.stderr)
        return 2
    entities, edges = load_dataset(root)
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as http:
        sec = SecEdgarProvider(SecEdgarConfig(user_agent=user_agent), ProviderContext(http=http))

        async def fetch(url: str) -> str:
            return (await sec.filings_document(FilingDocumentRequest(url=url))).text

        problems = await verify_evidence(edges, fetch)
    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"{len(edges)} edges, {len(entities)} entities, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(
        asyncio.run(main(Path(sys.argv[1] if len(sys.argv) > 1 else "data/demo/graph")))
    )
