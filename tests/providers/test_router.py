# SPDX-License-Identifier: AGPL-3.0-or-later
import asyncio
from datetime import date
from typing import Any

import httpx
import pytest

from cerno.plugin_sdk import (
    AuthError,
    Capability,
    NotFoundError,
    PlanRestrictedError,
    ProviderContext,
    ProviderError,
    RateLimit,
    RateLimitedError,
    Window,
)
from cerno.plugin_sdk.schemas import BarsRequest, MacroRequest, QuotesRequest, StreamRequest
from cerno.providers.budget import BudgetManager
from cerno.providers.cache import ResponseCache
from cerno.providers.circuit import CircuitBreaker, CircuitState
from cerno.providers.registry import ProviderRegistry
from cerno.providers.router import (
    AllProvidersFailedError,
    CapabilityRouter,
    MissingCapabilityError,
    Outcome,
)
from tests.providers.fakes import FakeClock, ScriptedProvider, bar, scripted

BARS = BarsRequest(symbol="AAPL", start=date(2026, 1, 1), end=date(2026, 11, 17))


def make_router(
    *classes: type[ScriptedProvider], priorities: Any = None, timeout: float = 1.0
) -> CapabilityRouter:
    clock = FakeClock()
    environ = {f"{cls.id.upper()}_API_KEY": "k" for cls in classes}
    registry = ProviderRegistry(classes, environ, ProviderContext(http=httpx.AsyncClient()))
    return CapabilityRouter(
        registry,
        BudgetManager(clock=clock),
        CircuitBreaker(clock=clock),
        ResponseCache(clock=clock),
        priorities=priorities,
        timeout=timeout,
        clock=clock,
    )


def provider(router: CapabilityRouter, pid: str) -> ScriptedProvider:
    p = router.registry.get(pid)
    assert isinstance(p, ScriptedProvider)
    return p


def raise_(exc: Exception) -> Any:
    def behaviour(_req: Any) -> Any:
        raise exc

    return behaviour


def chain_ids(
    router: CapabilityRouter, capability: Capability = Capability.BARS_DAILY
) -> list[str]:
    return [p.id for p in router.chain(capability)]


def test_chain_order_user_then_defaults_then_quality() -> None:
    classes = (
        scripted("zeta", quality=90),
        scripted("alpha", quality=10),
        scripted("tiingo"),
        scripted("polygon"),
    )
    assert chain_ids(make_router(*classes)) == ["polygon", "tiingo", "zeta", "alpha"]
    user = {Capability.BARS_DAILY: ["alpha", "not_installed"]}
    assert chain_ids(make_router(*classes, priorities=user)) == [
        "alpha",
        "polygon",
        "tiingo",
        "zeta",
    ]


async def test_returns_first_success_with_meta() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    routed = await router.call(Capability.BARS_DAILY, BARS)
    assert routed.data == [bar()]
    assert routed.provider == "pa"
    assert routed.cached is False
    assert routed.delayed is False
    assert routed.meta()["provider"] == "pa"
    assert provider(router, "pb").calls == 0


@pytest.mark.parametrize(
    ("failure", "outcome"),
    [
        (ProviderError("500"), Outcome.ERROR),
        (httpx.ConnectError("down"), Outcome.ERROR),
        (RateLimitedError(), Outcome.RATE_LIMITED),
        (AuthError("bad key"), Outcome.AUTH_ERROR),
        (KeyError("plugin bug"), Outcome.ERROR),
        (NotFoundError("no AAPL"), Outcome.NOT_FOUND),
    ],
)
async def test_falls_back_to_next_provider(failure: Exception, outcome: Outcome) -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(failure)
    routed = await router.call(Capability.BARS_DAILY, BARS)
    assert routed.provider == "pb"
    assert [a.outcome for a in routed.attempts] == [outcome, Outcome.OK]


async def test_timeout_falls_back() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"), timeout=0.05)

    async def slow(_req: Any) -> Any:
        await asyncio.sleep(1)

    provider(router, "pa").behaviour[Capability.BARS_DAILY] = slow
    routed = await router.call(Capability.BARS_DAILY, BARS)
    assert [a.outcome for a in routed.attempts] == [Outcome.TIMEOUT, Outcome.OK]


async def test_invalid_response_is_rejected() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = lambda _r: [{"close": "nope"}]
    routed = await router.call(Capability.BARS_DAILY, BARS)
    assert routed.attempts[0].outcome is Outcome.INVALID_RESPONSE


async def test_auth_error_opens_circuit_and_rate_limit_spends_budget() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(AuthError("bad key"))
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert router.breaker.state("pa") is CircuitState.OPEN

    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(RateLimitedError())
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert not router.budgets.can_spend("pa")
    second = await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert [a.outcome for a in second.attempts] == [Outcome.NO_BUDGET, Outcome.OK]


async def test_plan_restriction_skips_only_that_capability_for_a_day() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    pa = provider(router, "pa")
    pa.behaviour[Capability.BARS_DAILY] = raise_(PlanRestrictedError("paid endpoint"))
    first = await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert [a.outcome for a in first.attempts] == [Outcome.PLAN_RESTRICTED, Outcome.OK]
    assert router.breaker.state("pa") is CircuitState.CLOSED

    # Same provider still serves other capabilities.
    quotes = await router.call(Capability.QUOTES_SNAPSHOT, QuotesRequest(symbols=["A"]))
    assert quotes.provider == "pa"

    # Skipped without a call until the restriction expires.
    calls = pa.calls
    second = await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert second.attempts[0].outcome is Outcome.PLAN_RESTRICTED and pa.calls == calls
    pa.behaviour[Capability.BARS_DAILY] = lambda _r: [bar()]
    router._clock.advance(hours=24)  # type: ignore[attr-defined]
    third = await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert third.provider == "pa"


async def test_five_failures_skip_provider_until_cooldown() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(ProviderError("500"))
    for _ in range(5):
        await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    routed = await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert routed.attempts[0].outcome is Outcome.CIRCUIT_OPEN
    assert provider(router, "pa").calls == 5


async def test_budget_exhaustion_skips_provider() -> None:
    limited = scripted("pa", quality=90, rate_limits=(RateLimit(1, Window.MINUTE),))
    router = make_router(limited, scripted("pb"))
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    routed = await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert [a.outcome for a in routed.attempts] == [Outcome.NO_BUDGET, Outcome.OK]


async def test_cache_hit_makes_no_provider_call() -> None:
    router = make_router(scripted("pa"))
    await router.call(Capability.BARS_DAILY, BARS)
    again = await router.call(Capability.BARS_DAILY, BARS)
    assert again.cached is True
    assert again.provider == "pa"
    assert provider(router, "pa").calls == 1


async def test_all_not_found_raises_not_found() -> None:
    router = make_router(scripted("pa"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(NotFoundError("x"))
    with pytest.raises(NotFoundError):
        await router.call(Capability.BARS_DAILY, BARS)


async def test_all_failed_raises_with_attempts() -> None:
    router = make_router(scripted("pa"), scripted("pb"))
    for pid in ("pa", "pb"):
        provider(router, pid).behaviour[Capability.BARS_DAILY] = raise_(ProviderError("x"))
    with pytest.raises(AllProvidersFailedError) as exc:
        await router.call(Capability.BARS_DAILY, BARS)
    assert {a.provider for a in exc.value.attempts} == {"pa", "pb"}


async def test_missing_capability() -> None:
    router = make_router(scripted("pa"))
    assert router.missing([Capability.BARS_DAILY, Capability.MACRO_SERIES]) == ["macro.series"]
    with pytest.raises(MissingCapabilityError):
        await router.call(Capability.MACRO_SERIES, MacroRequest(series_id="DGS10"))


async def test_rejects_wrong_request_type_and_streams() -> None:
    router = make_router(scripted("pa"))
    with pytest.raises(TypeError):
        await router.call(Capability.BARS_DAILY, QuotesRequest(symbols=["A"]))
    with pytest.raises(TypeError):
        await router.call(Capability.QUOTES_STREAM, StreamRequest(symbols=["A"]))


async def test_stream_uses_best_provider() -> None:
    router = make_router(scripted("pa"))
    chosen, stream = await router.stream(
        Capability.QUOTES_STREAM, StreamRequest(symbols=["X", "Y"])
    )
    assert chosen.id == "pa"
    assert [q.symbol async for q in stream] == ["X", "Y"]


async def test_opening_a_stream_spends_budget_and_skips_spent_providers() -> None:
    router = make_router(scripted("pa", rate_limits=(RateLimit(1, Window.MINUTE),)), scripted("pb"))
    first, _ = await router.stream(Capability.QUOTES_STREAM, StreamRequest(symbols=["X"]))
    second, _ = await router.stream(Capability.QUOTES_STREAM, StreamRequest(symbols=["X"]))
    assert (first.id, second.id) == ("pa", "pb")


async def test_quotes_marked_delayed_unless_realtime() -> None:
    from cerno.plugin_sdk import CapabilitySpec, Latency

    caps = dict(ScriptedProvider.capabilities)
    caps[Capability.QUOTES_SNAPSHOT] = CapabilitySpec(latency=Latency.DELAYED)
    router = make_router(scripted("slow", capabilities=caps))
    routed = await router.call(Capability.QUOTES_SNAPSHOT, QuotesRequest(symbols=["AAPL"]))
    assert routed.delayed is True


def test_order_lists_unconfigured_providers_in_routing_order() -> None:
    clock = FakeClock()
    classes = (scripted("zeta", quality=90), scripted("tiingo"), scripted("alpha", quality=10))
    registry = ProviderRegistry(
        classes,
        {"ZETA_API_KEY": "k", "ALPHA_API_KEY": "k"},
        ProviderContext(http=httpx.AsyncClient()),
    )
    router = CapabilityRouter(registry, BudgetManager(clock=clock), CircuitBreaker(clock=clock),
                              ResponseCache(clock=clock), clock=clock)  # fmt: skip
    assert router.order(Capability.BARS_DAILY) == ["tiingo", "zeta", "alpha"]
    assert chain_ids(router) == ["zeta", "alpha"]  # tiingo has no key
    router.priorities[Capability.BARS_DAILY] = ["alpha"]
    assert router.order(Capability.BARS_DAILY) == ["alpha", "tiingo", "zeta"]


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (AuthError("Scripted rejected the API key"), "Scripted rejected the key"),
        (RateLimitedError(), "Scripted rate limit reached; calls pause until it resets"),
        (ProviderError("Scripted returned HTTP 502"), "Scripted returned HTTP 502"),
        # httpx text can include the request URL — and a key in its query string
        (
            httpx.ConnectError("GET https://x.test/q?apikey=SECRET failed"),
            "Scripted: network error (ConnectError)",
        ),
        (KeyError("plugin bug"), "Scripted call failed (KeyError)"),
    ],
)
async def test_last_failure_is_recorded_without_secrets(failure: Exception, message: str) -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(failure)
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    recorded = router.last_failure["pa"]
    assert recorded.message == message and "SECRET" not in recorded.message
    assert "pb" not in router.last_failure
    router.provider_changed("pa")  # new key → old failure forgotten
    assert "pa" not in router.last_failure


async def test_not_found_is_not_a_failure() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb"))
    provider(router, "pa").behaviour[Capability.BARS_DAILY] = raise_(NotFoundError("no AAPL"))
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    assert router.last_failure == {}


async def test_providers_narrow_and_order_the_chain() -> None:
    router = make_router(scripted("pa", quality=90), scripted("pb", quality=10), scripted("pc"))
    routed = await router.call(Capability.BARS_DAILY, BARS, providers=("pb", "pa", "nope"))
    assert routed.provider == "pb"
    assert provider(router, "pa").calls == 0
    # A cached answer from a provider outside the list is not used.
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)  # pa answers, cached
    again = await router.call(Capability.BARS_DAILY, BARS, providers=("pc",))
    assert again.provider == "pc" and not again.cached
    with pytest.raises(MissingCapabilityError):
        await router.call(Capability.BARS_DAILY, BARS, providers=("nope",))


async def test_budget_wait_says_when_a_spent_provider_is_back() -> None:
    limited = scripted("pa", rate_limits=(RateLimit(1, Window.MINUTE),))
    failing = scripted("pb")
    router = make_router(limited, failing)
    provider(router, "pb").behaviour[Capability.BARS_DAILY] = raise_(ProviderError("x"))
    await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    with pytest.raises(AllProvidersFailedError) as exc:
        await router.call(Capability.BARS_DAILY, BARS, use_cache=False)
    wait = router.budget_wait(exc.value)
    assert wait is not None and 0 < wait.total_seconds() <= 60

    with pytest.raises(AllProvidersFailedError) as only_errors:
        await router.call(Capability.BARS_DAILY, BARS, use_cache=False, providers=("pb",))
    assert router.budget_wait(only_errors.value) is None
