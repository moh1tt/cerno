# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared HTTP plumbing for keyed REST providers.

- Maps HTTP status codes to SDK errors, so the router can fall back correctly.
- Enforces the provider's short rate windows (second/minute/hour) on *every* request.
  The router budgets one call per capability call; some capabilities fan out into
  several requests (one per symbol), and this keeps those under the vendor's limit.
  Day/month caps stay with the router's persistent budget manager.
- Never puts URLs or query strings (which may hold keys) into errors or logs.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

import httpx

from cerno.plugin_sdk import (
    AuthError,
    NotFoundError,
    PlanRestrictedError,
    ProviderContext,
    ProviderError,
    RateLimit,
    RateLimitedError,
    Window,
)

WINDOW_SECONDS: dict[Window, float] = {
    Window.SECOND: 1.0,
    Window.MINUTE: 60.0,
    Window.HOUR: 3600.0,
}
SECRET_PARAM_RE = re.compile(
    r"((?:token|apikey|api_key|apiKey|access_key|api_token|key)=)[^&\s\"']+", re.IGNORECASE
)


class _RedactSecrets(logging.Filter):
    """Scrub key-looking query parameters from log records (httpx logs full URLs)."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = SECRET_PARAM_RE.sub(r"\1***", message)
        if redacted != message:
            record.msg, record.args = redacted, None
        return True


def install_log_redaction() -> None:
    for name in ("httpx", "httpcore", "websockets"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, _RedactSecrets) for f in logger.filters):
            logger.addFilter(_RedactSecrets())


install_log_redaction()


class RateGate:
    """Sliding-window limiter for short windows. Waits up to `max_wait`, else raises."""

    def __init__(
        self,
        limits: Sequence[RateLimit],
        *,
        max_wait: float = 2.0,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._windows = [
            (lim.calls, WINDOW_SECONDS[lim.per], deque[float]())
            for lim in limits
            if lim.per in WINDOW_SECONDS
        ]
        self._max_wait = max_wait
        self._now = monotonic
        self._sleep = sleep
        self._lock = asyncio.Lock()

    def _wait_needed(self, now: float) -> float:
        wait = 0.0
        for calls, span, stamps in self._windows:
            while stamps and stamps[0] <= now - span:
                stamps.popleft()
            if len(stamps) >= calls:
                wait = max(wait, stamps[0] + span - now)
        return wait

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = self._now()
                wait = self._wait_needed(now)
                if wait <= 0:
                    for _, _, stamps in self._windows:
                        stamps.append(now)
                    return
                if wait > self._max_wait:
                    raise RateLimitedError("local rate limit reached", retry_after=wait)
                await self._sleep(wait)


class RestClient:
    """GET JSON from one vendor's API with auth, pacing and error mapping."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        ctx: ProviderContext,
        limits: Sequence[RateLimit],
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str] | None = None,
        gate: RateGate | None = None,
        classify: Callable[[httpx.Response], ProviderError | None] | None = None,
    ) -> None:
        """`classify` may turn an error response into a specific SDK error (e.g. a vendor
        that answers both bad keys and paid-only endpoints with 403); return None to fall
        back to the default status mapping."""
        self.name = name
        self._classify = classify
        self._base = base_url.rstrip("/")
        self._ctx = ctx
        self._headers = {"User-Agent": ctx.user_agent, **(headers or {})}
        self._params = dict(params or {})
        self._gate = gate or RateGate(limits)

    async def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        return await self._request("GET", path, params)

    async def post_json(self, path: str, body: Any, params: Mapping[str, Any] | None = None) -> Any:
        """POST a JSON body (batch APIs such as OpenFIGI's mapping endpoint)."""
        return await self._request("POST", path, params, body)

    async def _request(
        self,
        method: str,
        path: str,
        params: Mapping[str, Any] | None = None,
        body: Any = None,
    ) -> Any:
        await self._gate.acquire()
        query = {**self._params, **{k: v for k, v in (params or {}).items() if v is not None}}
        try:
            r = await self._ctx.http.request(
                method,
                f"{self._base}/{path.lstrip('/')}",
                params=query,
                headers=self._headers,
                json=body,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: network error ({type(exc).__name__})") from None
        self._raise_for_status(r, path)
        try:
            return r.json()
        except ValueError:
            raise ProviderError(f"{self.name} returned a non-JSON response") from None

    def _raise_for_status(self, r: httpx.Response, path: str) -> None:
        code = r.status_code
        if code < 400:
            return
        if self._classify is not None and (error := self._classify(r)) is not None:
            raise error
        if code == 401:
            raise AuthError(f"{self.name} rejected the API key")
        if code in (402, 403):
            raise PlanRestrictedError(
                f"{self.name}: your plan doesn't include {path.split('?')[0]}"
            )
        if code == 404:
            raise NotFoundError(f"{self.name} has no data for this request")
        if code == 429:
            raise RateLimitedError(f"{self.name} rate limit hit", retry_after=_retry_after(r))
        raise ProviderError(f"{self.name} returned HTTP {code}")


def _retry_after(r: httpx.Response) -> float | None:
    value = r.headers.get("retry-after")
    try:
        return float(value) if value else None
    except ValueError:
        return None
