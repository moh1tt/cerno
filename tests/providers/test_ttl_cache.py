# SPDX-License-Identifier: AGPL-3.0-or-later
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from cerno.core.paths import DataDir
from cerno.plugin_sdk import Capability
from cerno.plugin_sdk.schemas import BarsRequest, ChatMessage, ChatRequest, ChatResponse
from cerno.providers.cache import ResponseCache, cache_key
from cerno.providers.ttl import NEW_YORK, expires_at, next_daily_bar_refresh
from cerno.storage import open_storage
from tests.providers.fakes import FakeClock, bar

REQ = BarsRequest(symbol="AAPL", start=date(2025, 1, 1), end=date(2026, 11, 17))


def ny(*args: int) -> datetime:
    return datetime(*args, tzinfo=NEW_YORK)


def test_daily_bars_refresh_after_next_weekday_close() -> None:
    assert next_daily_bar_refresh(ny(2026, 11, 17, 10, 0)) == ny(2026, 11, 17, 17, 0)  # Tue
    assert next_daily_bar_refresh(ny(2026, 11, 17, 17, 0)) == ny(2026, 11, 18, 17, 0)
    assert next_daily_bar_refresh(ny(2026, 11, 20, 18, 0)) == ny(2026, 11, 23, 17, 0)  # Fri→Mon
    assert next_daily_bar_refresh(ny(2026, 11, 21, 12, 0)) == ny(2026, 11, 23, 17, 0)  # Sat


def test_fixed_ttls_and_uncached() -> None:
    now = datetime(2026, 11, 18, tzinfo=UTC)
    assert expires_at(Capability.QUOTES_SNAPSHOT, now) == now + timedelta(seconds=5)
    assert expires_at(Capability.REFERENCE_PROFILE, now) == now + timedelta(days=7)
    assert expires_at(Capability.LLM_CHAT, now) is None
    assert expires_at(Capability.QUOTES_STREAM, now) is None
    assert all(expires_at(c, now) is None or expires_at(c, now) > now for c in Capability)


def test_cache_key_depends_on_request() -> None:
    other = REQ.model_copy(update={"symbol": "MSFT"})
    assert cache_key(Capability.BARS_DAILY, REQ) != cache_key(Capability.BARS_DAILY, other)
    assert cache_key(Capability.BARS_DAILY, REQ) == cache_key(
        Capability.BARS_DAILY, BarsRequest.model_validate(REQ.model_dump())
    )


def test_cache_hit_expiry_and_persistence(tmp_path: Path) -> None:
    storage = open_storage(DataDir(tmp_path / "d"))
    clock = FakeClock(ny(2026, 11, 18, 12, 0).astimezone(UTC))
    try:
        cache = ResponseCache(storage.sessions, clock)
        assert cache.get(Capability.BARS_DAILY, REQ) is None
        cache.set(Capability.BARS_DAILY, REQ, "tiingo", [bar(123.0)])

        # A fresh process reads it back from SQLite, typed.
        reopened = ResponseCache(storage.sessions, clock)
        hit = reopened.get(Capability.BARS_DAILY, REQ)
        assert hit is not None
        assert hit.provider == "tiingo"
        assert hit.value == [bar(123.0)]

        clock.advance(hours=5)  # past 17:00 New York
        assert reopened.get(Capability.BARS_DAILY, REQ) is None
        assert reopened.purge_expired() == 1
    finally:
        storage.close()


def test_uncached_capabilities_are_not_stored() -> None:
    cache = ResponseCache(clock=FakeClock())
    req = ChatRequest(messages=[ChatMessage(role="user", content="hi")])
    assert (
        cache.set(Capability.LLM_CHAT, req, "ollama", ChatResponse(content="x", model="m")) is None
    )
    assert cache.get(Capability.LLM_CHAT, req) is None


def test_memory_lru_is_bounded() -> None:
    cache = ResponseCache(clock=FakeClock(), memory_size=2)
    for symbol in ("A", "B", "C"):
        cache.set(Capability.BARS_DAILY, REQ.model_copy(update={"symbol": symbol}), "p", [bar()])
    assert cache.get(Capability.BARS_DAILY, REQ.model_copy(update={"symbol": "A"})) is None
    assert cache.get(Capability.BARS_DAILY, REQ.model_copy(update={"symbol": "C"})) is not None
