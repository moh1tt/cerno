# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared REST client: rate gate, error mapping, log redaction."""

from __future__ import annotations

import logging

import httpx
import pytest

from cerno.plugin_sdk import (
    NotFoundError,
    ProviderContext,
    ProviderError,
    RateLimit,
    RateLimitedError,
    Window,
)
from cerno.providers.builtin._rest import RateGate, RestClient, install_log_redaction


class FakeTime:
    def __init__(self) -> None:
        self.t = 100.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.t

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


@pytest.mark.asyncio
async def test_gate_waits_for_short_windows() -> None:
    clock = FakeTime()
    gate = RateGate([RateLimit(2, Window.SECOND)], monotonic=clock.monotonic, sleep=clock.sleep)
    for _ in range(3):
        await gate.acquire()
    assert clock.slept == [pytest.approx(1.0)]


@pytest.mark.asyncio
async def test_gate_raises_when_wait_is_too_long() -> None:
    clock = FakeTime()
    gate = RateGate(
        [RateLimit(1, Window.MINUTE), RateLimit(5, Window.DAY)],
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )
    await gate.acquire()
    with pytest.raises(RateLimitedError) as info:
        await gate.acquire()
    assert info.value.retry_after == pytest.approx(60.0)
    clock.t += 60
    await gate.acquire()  # window slid; day limits are the router's job


def client(handler) -> RestClient:  # type: ignore[no-untyped-def]
    ctx = ProviderContext(http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return RestClient(
        name="Vendor",
        base_url="https://api.example.com/v1/",
        ctx=ctx,
        limits=(),
        params={"apikey": "SECRET"},
    )


@pytest.mark.asyncio
async def test_get_json_merges_params_and_drops_nones() -> None:
    seen: list[httpx.Request] = []

    def handle(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json={"ok": True})

    assert await client(handle).get_json("/thing", {"a": 1, "b": None}) == {"ok": True}
    assert seen[0].url.path == "/v1/thing"
    assert dict(seen[0].url.params) == {"apikey": "SECRET", "a": "1"}


@pytest.mark.asyncio
async def test_errors_never_mention_the_key() -> None:
    def boom(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed {r.url}")

    with pytest.raises(ProviderError) as info:
        await client(boom).get_json("x")
    assert "SECRET" not in str(info.value) and info.value.__cause__ is None

    with pytest.raises(NotFoundError):
        await client(lambda r: httpx.Response(404)).get_json("x")
    with pytest.raises(RateLimitedError) as limited:
        await client(lambda r: httpx.Response(429, headers={"Retry-After": "7"})).get_json("x")
    assert limited.value.retry_after == 7
    with pytest.raises(ProviderError, match="non-JSON"):
        await client(lambda r: httpx.Response(200, text="<html>")).get_json("x")


def test_log_redaction(caplog: pytest.LogCaptureFixture) -> None:
    install_log_redaction()
    install_log_redaction()  # idempotent
    logger = logging.getLogger("httpx")
    assert sum(type(f).__name__ == "_RedactSecrets" for f in logger.filters) == 1
    with caplog.at_level(logging.INFO, logger="httpx"):
        logger.info(
            'HTTP Request: GET %s "200"', "https://x.test/q?symbol=A&apikey=SECRET&token=T2"
        )
    assert "SECRET" not in caplog.text and "T2" not in caplog.text
    assert "symbol=A" in caplog.text
