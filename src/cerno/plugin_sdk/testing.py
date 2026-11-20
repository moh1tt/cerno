# SPDX-License-Identifier: Apache-2.0
"""Contract test kit for provider plugins (`pip install "cerno-terminal[testing]"`).

Subclass `ProviderContract` in your test suite::

    from cerno.plugin_sdk.testing import ProviderContract

    class TestFooContract(ProviderContract):
        provider_cls = FooProvider
        config = FooConfig(api_key=SecretStr("test-key"))
        samples = {Capability.BARS_DAILY: BarsRequest(symbol="AAPL", start=..., end=...)}
        cassette_dir = Path(__file__).parent / "cassettes" / "foo"

HTTP is replayed from vcrpy cassettes; CI never touches the network. To (re)record with
real credentials: `CERNO_RECORD=1 FOO_API_KEY=... pytest tests/test_foo.py`. Secrets in
common headers and query parameters are scrubbed from cassettes automatically.
Without a `cassette_dir`, any HTTP request fails the test (for offline plugins).

Streaming capabilities that use `ctx.ws_connect` replay received frames from
`<cassette_dir>/<capability>.ws.jsonl`, one JSON object per line: `{"recv": "<frame>"}`.
Recording writes the same file; frames the plugin sends are not stored.
"""

from __future__ import annotations

import inspect
import json
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import (
    AbstractAsyncContextManager,
    AbstractContextManager,
    asynccontextmanager,
    nullcontext,
)
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from pydantic import BaseModel, SecretStr, TypeAdapter

from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.provider import (
    PROVIDER_ID_RE,
    CapabilitySpec,
    Clock,
    Health,
    Provider,
    ProviderContext,
    RateLimit,
)
from cerno.plugin_sdk.schemas import Model
from cerno.plugin_sdk.ws import WebSocket, WebSocketClosedError, default_ws_connect

SECRET_HINTS = ("key", "secret", "token", "password")
SCRUBBED_HEADERS = (
    "authorization",
    "x-api-key",
    "x-finnhub-token",
    "apca-api-key-id",
    "apca-api-secret-key",
    "cookie",
    "set-cookie",
)
SCRUBBED_PARAMS = ("token", "apikey", "api_key", "apiKey", "key", "access_key", "api_token")


def _block_network(request: httpx.Request) -> httpx.Response:
    raise AssertionError(
        f"Network access in contract tests: {request.method} {request.url}. "
        "Set `cassette_dir` and record fixtures with CERNO_RECORD=1."
    )


class FixedClock:
    """A `Clock` that always returns the same instant."""

    def __init__(self, at: datetime) -> None:
        self._at = at

    def now(self) -> datetime:
        return self._at


class ReplaySocket:
    """Plays back recorded frames; raises `WebSocketClosedError` once they run out."""

    def __init__(self, frames: list[str]) -> None:
        self._frames = list(frames)
        self.sent: list[str] = []

    async def send(self, message: str) -> None:
        self.sent.append(message)

    async def recv(self) -> str | bytes:
        if not self._frames:
            raise WebSocketClosedError("end of recorded frames")
        return self._frames.pop(0)


class _RecordingSocket:
    def __init__(self, inner: WebSocket, path: Path) -> None:
        self._inner = inner
        self._path = path

    async def send(self, message: str) -> None:
        await self._inner.send(message)

    async def recv(self) -> str | bytes:
        frame = await self._inner.recv()
        text = frame.decode() if isinstance(frame, bytes) else frame
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"recv": text}) + "\n")
        return frame


class ProviderContract:
    provider_cls: ClassVar[type[Provider]]
    config: ClassVar[BaseModel]
    samples: ClassVar[Mapping[Capability, Model]] = {}
    cassette_dir: ClassVar[Path | None] = None
    allow_empty: ClassVar[frozenset[Capability]] = frozenset()
    """Capabilities whose sample may legitimately return an empty list."""
    stream_items: ClassVar[int] = 3
    """How many items to read from each streaming sample."""
    clock: ClassVar[Clock | None] = None
    """Fixed clock for plugins whose requests depend on today's date (keeps cassettes valid)."""

    # --- helpers --------------------------------------------------------------------

    def _cassette(self, name: str) -> AbstractContextManager[Any]:
        if self.cassette_dir is None:
            return nullcontext()
        import vcr  # type: ignore[import-untyped]  # lazy: only for plugins with HTTP fixtures

        recorder = vcr.VCR(
            cassette_library_dir=str(self.cassette_dir),
            record_mode="once" if os.environ.get("CERNO_RECORD") else "none",
            filter_headers=list(SCRUBBED_HEADERS),
            filter_query_parameters=list(SCRUBBED_PARAMS),
            decode_compressed_response=True,
            match_on=["method", "scheme", "host", "port", "path", "query"],
        )
        cassette: AbstractContextManager[Any] = recorder.use_cassette(f"{name}.yaml")
        return cassette

    def _client(self) -> httpx.AsyncClient:
        if self.cassette_dir is None:
            return httpx.AsyncClient(transport=httpx.MockTransport(_block_network))
        return httpx.AsyncClient(timeout=30)

    _ws_name: str = "stream"

    def _ws_connect(self, url: str) -> AbstractAsyncContextManager[WebSocket]:
        @asynccontextmanager
        async def connect() -> AsyncIterator[WebSocket]:
            if self.cassette_dir is None:
                raise AssertionError(
                    "WebSocket access in contract tests; set `cassette_dir` and record frames."
                )
            path = self.cassette_dir / f"{self._ws_name}.ws.jsonl"
            if os.environ.get("CERNO_RECORD") and not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                async with default_ws_connect(url) as real:
                    yield _RecordingSocket(real, path)
                return
            if not path.exists():
                raise AssertionError(f"missing WebSocket fixture {path.name}")
            lines = path.read_text(encoding="utf-8").splitlines()
            yield ReplaySocket([json.loads(line)["recv"] for line in lines if line.strip()])

        return connect()

    def _provider(self, http: httpx.AsyncClient) -> Provider:
        ctx = ProviderContext(http=http, user_agent="cerno-tests", ws_connect=self._ws_connect)
        if self.clock is not None:
            ctx.clock = self.clock
        return self.provider_cls(self.config, ctx)

    # --- static contract ------------------------------------------------------------

    def test_metadata(self) -> None:
        cls = self.provider_cls
        assert issubclass(cls, Provider)
        assert PROVIDER_ID_RE.match(cls.id), f"id {cls.id!r} must match {PROVIDER_ID_RE.pattern}"
        assert cls.display_name.strip(), "display_name is required"
        assert cls.homepage.startswith("https://"), "homepage must be an https URL"
        for url in (cls.signup_url, cls.terms_url):
            assert url is None or url.startswith("https://")
        assert cls.capabilities, "declare at least one capability"
        for capability, spec in cls.capabilities.items():
            assert isinstance(capability, Capability), f"unknown capability {capability!r}"
            assert isinstance(spec, CapabilitySpec)
            assert 0 <= spec.quality <= 100
            assert spec.cost >= 1
        assert all(isinstance(r, RateLimit) for r in cls.rate_limits)
        if cls.requires_key:
            assert cls.rate_limits, "providers with keys must declare their rate limits"
            assert cls.signup_url, "providers with keys must link to where users get one"

    def test_config_schema_protects_secrets(self) -> None:
        schema = self.provider_cls.config_schema
        assert issubclass(schema, BaseModel)
        for name, info in schema.model_fields.items():
            if any(hint in name.lower() for hint in SECRET_HINTS):
                assert info.annotation in (SecretStr, SecretStr | None), (
                    f"config field {name!r} looks secret; type it as SecretStr"
                )

    def test_implements_declared_capabilities(self) -> None:
        for capability in self.provider_cls.capabilities:
            method = getattr(self.provider_cls, capability.method_name, None)
            assert method is not None, f"missing method {capability.method_name}()"
            if capability.signature.streaming:
                assert inspect.isasyncgenfunction(method), (
                    f"{capability.method_name} must be an async generator"
                )
            else:
                assert inspect.iscoroutinefunction(method), (
                    f"{capability.method_name} must be async"
                )

    def test_samples_cover_capabilities(self) -> None:
        missing = set(self.provider_cls.capabilities) - set(self.samples)
        assert not missing, f"add samples for: {sorted(c.value for c in missing)}"
        for capability, request in self.samples.items():
            assert isinstance(request, capability.signature.request)

    def test_repr_hides_secrets(self) -> None:
        provider = self._provider(httpx.AsyncClient())
        for value in self.config.model_dump().values():
            if isinstance(value, SecretStr):
                assert value.get_secret_value() not in repr(provider)

    # --- behaviour against recorded fixtures ----------------------------------------

    @pytest.mark.asyncio
    async def test_healthcheck(self) -> None:
        async with self._client() as http:
            with self._cassette("healthcheck"):
                health = await self._provider(http).healthcheck()
        assert isinstance(health, Health)
        assert health.ok, f"healthcheck failed: {health.message}"

    @pytest.mark.asyncio
    async def test_samples_return_valid_data(self) -> None:
        async with self._client() as http:
            provider = self._provider(http)
            try:
                for capability, request in self.samples.items():
                    self._ws_name = capability.value
                    with self._cassette(capability.value):
                        result = await self._run(provider, capability, request)
                    response_type: Any = capability.signature.response
                    if capability.signature.streaming:
                        response_type = list[response_type]
                    adapter: TypeAdapter[Any] = TypeAdapter(response_type)
                    adapter.validate_python(result)
                    if isinstance(result, list) and capability not in self.allow_empty:
                        assert result, f"{capability.value} sample returned no data"
            finally:
                await provider.aclose()

    async def _run(self, provider: Provider, capability: Capability, request: Model) -> Any:
        method = getattr(provider, capability.method_name)
        if not capability.signature.streaming:
            return await method(request)
        items: list[Any] = []
        stream = method(request)
        try:
            async for item in stream:
                items.append(item)
                if len(items) >= self.stream_items:
                    break
        finally:
            await stream.aclose()  # release sockets the stream opened
        return items
