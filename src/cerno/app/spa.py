# SPDX-License-Identifier: AGPL-3.0-or-later
"""Serve the built React SPA with client-side-routing fallback to index.html."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

PACKAGE_DIST = Path(__file__).resolve().parent.parent / "web_dist"  # bundled in the wheel (P0-06)
SOURCE_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"  # dev / source checkout

NOT_BUILT_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Cerno</title></head><body style="font-family:system-ui;max-width:40rem;margin:4rem auto">
<h1>Cerno API is running</h1>
<p>The web UI hasn't been built. Run <code>pnpm install &amp;&amp; pnpm build</code>, or use
<code>cerno dev</code> for hot reload on <a href="http://localhost:5173">localhost:5173</a>.</p>
</body></html>"""


def find_dist(override: Path | None) -> Path | None:
    candidates = [override] if override else [PACKAGE_DIST, SOURCE_DIST]
    for candidate in candidates:
        if candidate and (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


def build_router(dist: Path | None) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.get("/{path:path}")
    async def spa(path: str, request: Request) -> Response:
        if path.startswith(("api/", "ws")):
            raise HTTPException(status_code=404)
        if dist is None:
            return HTMLResponse(NOT_BUILT_HTML)
        target = (dist / path).resolve()
        if path and target.is_file() and target.is_relative_to(dist):
            headers = (
                {"Cache-Control": "public, max-age=31536000, immutable"}
                if path.startswith("assets/")
                else {}
            )
            return FileResponse(target, headers=headers)
        # Unknown paths are client-side routes (e.g. /t/AAPL).
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return router
