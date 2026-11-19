# SPDX-License-Identifier: AGPL-3.0-or-later
"""Optional single-password protection for LAN-exposed instances.

Active only when CERNO_PASSWORD is set. Browsers authenticate with HTTP Basic
(any username); on success a signed session cookie is set so the WebSocket,
which can't send Basic credentials reliably, is authenticated by cookie.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

COOKIE_NAME = "cerno_session"
OPEN_PATHS = frozenset({"/api/v1/health"})


def _session_token(password: str, salt: bytes) -> str:
    return hmac.new(salt, password.encode(), hashlib.sha256).hexdigest()


class PasswordMiddleware:
    def __init__(self, app: ASGIApp, password: str) -> None:
        self.app = app
        self.password = password
        # A fresh salt per process: restarting the server signs everyone out.
        self.token = _session_token(password, secrets.token_bytes(32))

    def _basic_ok(self, headers: Headers) -> bool:
        auth = headers.get("authorization", "")
        scheme, _, encoded = auth.partition(" ")
        if scheme.lower() != "basic" or not encoded:
            return False
        try:
            decoded = base64.b64decode(encoded, validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            return False
        _, _, supplied = decoded.partition(":")
        return hmac.compare_digest(supplied.encode(), self.password.encode())

    def _cookie_ok(self, headers: Headers) -> bool:
        for part in headers.get("cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE_NAME and hmac.compare_digest(value, self.token):
                return True
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"} or scope["path"] in OPEN_PATHS:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if self._cookie_ok(headers):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401})
            return
        if not self._basic_ok(headers):
            response = PlainTextResponse(
                "Authentication required",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Cerno", charset="UTF-8"'},
            )
            await response(scope, receive, send)
            return

        cookie = f"{COOKIE_NAME}={self.token}; Path=/; HttpOnly; SameSite=Strict"

        async def send_with_cookie(message: dict[str, object]) -> None:
            if message["type"] == "http.response.start":
                raw = list(message.get("headers", []))  # type: ignore[call-overload]
                raw.append((b"set-cookie", cookie.encode()))
                message["headers"] = raw
            await send(message)

        await self.app(scope, receive, send_with_cookie)  # type: ignore[arg-type]
