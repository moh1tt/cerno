# SPDX-License-Identifier: AGPL-3.0-or-later
"""Capability router (MD-3, MD-4, MD-8): the only path from features to provider plugins.

For a capability it walks the provider chain (user priority → defaults → declared
quality), skipping providers whose circuit is open or whose budget is spent, and falls
back on errors, rate limits and timeouts. Successful responses are cached.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

import httpx
from pydantic import TypeAdapter, ValidationError

from cerno.plugin_sdk import (
    AuthError,
    Capability,
    Clock,
    Latency,
    NotFoundError,
    PlanRestrictedError,
    Provider,
    ProviderError,
    RateLimitedError,
    SystemClock,
)
from cerno.plugin_sdk.schemas import Model
from cerno.providers.budget import BudgetManager
from cerno.providers.cache import ResponseCache
from cerno.providers.circuit import CircuitBreaker
from cerno.providers.registry import ProviderRegistry

log = logging.getLogger(__name__)
PLAN_RESTRICTED_TTL = timedelta(hours=24)
"""How long a provider is skipped for a capability its plan doesn't include."""

C = Capability
# Smart defaults by data quality; user order from Settings wins (MD-3).
DEFAULT_PRIORITIES: dict[Capability, tuple[str, ...]] = {
    C.QUOTES_SNAPSHOT: ("polygon", "alpaca", "finnhub", "fmp", "tiingo", "twelvedata", "demo"),
    C.QUOTES_STREAM: ("polygon", "alpaca", "finnhub", "demo"),
    C.BARS_DAILY: ("polygon", "tiingo", "fmp", "finnhub", "alphavantage", "twelvedata", "demo"),
    C.BARS_INTRADAY: ("polygon", "alpaca", "twelvedata", "finnhub", "demo"),
    C.FUNDAMENTALS_STATEMENTS: ("fmp", "alphavantage", "finnhub", "sec_edgar", "demo"),
    C.FUNDAMENTALS_FACTS_ASREPORTED: ("sec_edgar", "demo"),
    # SEC first: its CIKs tie share classes (GOOG/GOOGL) to one issuer (MD-10, MD-12).
    C.REFERENCE_UNIVERSE: ("sec_edgar", "alpaca", "polygon", "fmp", "finnhub", "demo"),
    C.REFERENCE_IDENTIFIERS: ("openfigi",),
    C.REFERENCE_CUSIP: ("openfigi",),
    C.FILINGS_LIST: ("sec_edgar", "demo"),
    C.FILINGS_LATEST: ("sec_edgar",),
    C.FILINGS_DOCUMENT: ("sec_edgar", "demo"),
    C.OWNERSHIP_INSIDERS: ("sec_edgar", "finnhub", "fmp", "demo"),
    C.OWNERSHIP_INSTITUTIONS: ("sec_edgar", "fmp", "demo"),
    C.OWNERSHIP_13F_DATASETS: ("sec_edgar",),
    C.OWNERSHIP_13F_HOLDINGS: ("sec_edgar",),
    C.NEWS_HEADLINES: ("finnhub", "alpaca", "fmp", "marketaux", "tiingo", "polygon", "demo"),
    C.MACRO_SERIES: ("fred", "demo"),
    C.LLM_CHAT: ("ollama", "anthropic", "openai"),
    C.LLM_EMBED: ("ollama", "openai"),
}


class Outcome(StrEnum):
    OK = "ok"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    AUTH_ERROR = "auth_error"
    PLAN_RESTRICTED = "plan_restricted"
    ERROR = "error"
    TIMEOUT = "timeout"
    INVALID_RESPONSE = "invalid_response"
    CIRCUIT_OPEN = "circuit_open"
    NO_BUDGET = "no_budget"


@dataclass(frozen=True, slots=True)
class Attempt:
    provider: str
    outcome: Outcome
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Routed[T]:
    data: T
    provider: str
    fetched_at: datetime
    delayed: bool
    cached: bool
    attempts: tuple[Attempt, ...] = field(default_factory=tuple)

    def meta(self) -> dict[str, Any]:
        """Fields for the response envelope's `meta` (MD-8)."""
        return {"provider": self.provider, "fetched_at": self.fetched_at, "delayed": self.delayed}


class MissingCapabilityError(LookupError):
    """No configured provider offers this capability."""

    def __init__(self, capability: Capability) -> None:
        super().__init__(f"no configured provider offers {capability.value}")
        self.capability = capability


class AllProvidersFailedError(RuntimeError):
    def __init__(self, capability: Capability, attempts: Sequence[Attempt]) -> None:
        summary = ", ".join(f"{a.provider}={a.outcome.value}" for a in attempts)
        super().__init__(f"{capability.value}: all providers failed ({summary})")
        self.capability = capability
        self.attempts = tuple(attempts)


@dataclass(frozen=True, slots=True)
class ProviderFailure:
    """Most recent failed call to a provider, for Settings > Providers (never holds secrets)."""

    at: datetime
    outcome: Outcome
    message: str


# Outcomes that say something is wrong with the provider (not "no data" or "not in plan").
_FAILURES = {"rate_limited", "auth_error", "timeout", "invalid_response", "error"}


class CapabilityRouter:
    def __init__(
        self,
        registry: ProviderRegistry,
        budgets: BudgetManager,
        breaker: CircuitBreaker,
        cache: ResponseCache,
        priorities: Mapping[Capability, Sequence[str]] | None = None,
        timeout: float = 15.0,
        clock: Clock | None = None,
    ) -> None:
        self.registry = registry
        self.budgets = budgets
        self.breaker = breaker
        self.cache = cache
        self.priorities = dict(priorities or {})
        self.timeout = timeout
        self._clock = clock or SystemClock()
        self._adapters: dict[Capability, TypeAdapter[Any]] = {}
        self._restricted: dict[tuple[str, Capability], datetime] = {}
        self.last_failure: dict[str, ProviderFailure] = {}
        for provider in registry.instances.values():
            budgets.register(provider.id, type(provider).rate_limits)

    def order(self, capability: Capability) -> list[str]:
        """Every installed provider of `capability`, configured or not, in routing order:
        user priority → defaults → declared quality."""
        classes = {cls.id: cls for cls in self.registry.classes.values()}
        classes.update({p.id: type(p) for p in self.registry.instances.values()})
        quality = {
            pid: cls.capabilities[capability].quality
            for pid, cls in classes.items()
            if capability in cls.capabilities
        }
        ordered: list[str] = []
        for source in (self.priorities.get(capability, ()), DEFAULT_PRIORITIES.get(capability, ())):
            ordered += [pid for pid in source if pid in quality and pid not in ordered]
        rest = sorted((p for p in quality if p not in ordered), key=lambda p: (-quality[p], p))
        return ordered + rest

    def chain(self, capability: Capability) -> list[Provider]:
        """Configured providers for `capability`, best first."""
        instances = {p.id: p for p in self.registry.supporting(capability)}
        return [instances[pid] for pid in self.order(capability) if pid in instances]

    def provider_changed(self, provider_id: str) -> None:
        """A provider was (re)configured: register its budgets, forget its past failures."""
        provider = self.registry.get(provider_id)
        if provider is not None:
            self.budgets.register(provider_id, type(provider).rate_limits)
        self.breaker.success(provider_id)
        self.last_failure.pop(provider_id, None)
        for key in [k for k in self._restricted if k[0] == provider_id]:
            del self._restricted[key]

    def restricted_capabilities(self, provider_id: str) -> list[Capability]:
        """Capabilities currently skipped for this provider because its plan lacks them."""
        return [c for (pid, c) in list(self._restricted) if pid == provider_id
                and self.plan_restricted(pid, c)]  # fmt: skip

    def plan_restricted(self, provider_id: str, capability: Capability) -> bool:
        until = self._restricted.get((provider_id, capability))
        if until is None:
            return False
        if self._clock.now() >= until:
            del self._restricted[(provider_id, capability)]
            return False
        return True

    def missing(self, capabilities: Sequence[Capability]) -> list[str]:
        """Capabilities with no configured provider, for `meta.missing_capabilities`."""
        return [c.value for c in capabilities if not self.registry.supporting(c)]

    async def call(
        self,
        capability: Capability,
        request: Model,
        *,
        use_cache: bool = True,
        providers: Sequence[str] | None = None,
    ) -> Routed[Any]:
        """Call the best available provider, falling back down the chain.

        `providers` narrows the chain to those ids, tried in the order given; for jobs that
        need a field only some providers fill (e.g. SIC codes) and must not spend other
        providers' budgets. Budgets, circuit breakers and caching still apply.
        """
        signature = capability.signature
        if signature.streaming:
            raise TypeError(f"{capability.value} is a stream; use CapabilityRouter.stream()")
        if not isinstance(request, signature.request):
            raise TypeError(
                f"{capability.value} expects {signature.request.__name__}, "
                f"got {type(request).__name__}"
            )
        hit = self.cache.get(capability, request) if use_cache else None
        if hit is not None and (providers is None or hit.provider in providers):
            delayed = self._delayed(hit.provider, capability)
            return Routed(hit.value, hit.provider, hit.fetched_at, delayed, cached=True)

        chain = self.chain(capability)
        if providers is not None:
            by_id = {p.id: p for p in chain}
            chain = [by_id[pid] for pid in providers if pid in by_id]
        if not chain:
            raise MissingCapabilityError(capability)

        attempts: list[Attempt] = []
        for provider in chain:
            attempt, value = await self._try(provider, capability, request)
            attempts.append(attempt)
            if attempt.outcome is Outcome.OK:
                self.cache.set(capability, request, provider.id, value)
                return Routed(
                    value,
                    provider.id,
                    self._clock.now(),
                    self._delayed(provider.id, capability),
                    cached=False,
                    attempts=tuple(attempts),
                )
        if all(a.outcome is Outcome.NOT_FOUND for a in attempts):
            raise NotFoundError(f"{capability.value}: no provider has data for this request")
        raise AllProvidersFailedError(capability, attempts)

    def budget_wait(self, error: AllProvidersFailedError) -> timedelta | None:
        """How long until the first provider that was out of budget can be called again;
        None when none was (waiting won't help)."""
        waits = [
            self.budgets.next_available(a.provider)
            - self._clock.now().astimezone(UTC).replace(tzinfo=None)
            for a in error.attempts
            if a.outcome in (Outcome.NO_BUDGET, Outcome.RATE_LIMITED)
        ]
        return max(min(waits), timedelta(0)) if waits else None

    async def stream(
        self,
        capability: Capability,
        request: Model,
        *,
        providers: Sequence[str] | None = None,
    ) -> tuple[Provider, AsyncIterator[Any]]:
        """Open a stream on the best available provider (fallback is the caller's job);
        `providers` limits and orders the candidates, like `call`."""
        if not capability.signature.streaming:
            raise TypeError(f"{capability.value} is not a stream")
        chain = self.chain(capability)
        if providers is not None:
            by_id = {p.id: p for p in chain}
            chain = [by_id[pid] for pid in providers if pid in by_id]
        for provider in chain:
            if (
                self.breaker.allow(provider.id)
                and not self.plan_restricted(provider.id, capability)
                and self.budgets.try_spend(
                    provider.id, type(provider).capabilities[capability].cost
                )
            ):
                method = getattr(provider, capability.method_name)
                return provider, method(request)
        raise MissingCapabilityError(capability)

    async def _try(
        self, provider: Provider, capability: Capability, request: Model
    ) -> tuple[Attempt, Any]:
        attempt, value = await self._attempt(provider, capability, request)
        if attempt.outcome.value in _FAILURES:
            self.last_failure[provider.id] = ProviderFailure(
                self._clock.now(), attempt.outcome, _failure_message(provider, attempt)
            )
        return attempt, value

    async def _attempt(
        self, provider: Provider, capability: Capability, request: Model
    ) -> tuple[Attempt, Any]:
        pid = provider.id
        if self.plan_restricted(pid, capability):
            return Attempt(pid, Outcome.PLAN_RESTRICTED), None
        if not self.breaker.allow(pid):
            return Attempt(pid, Outcome.CIRCUIT_OPEN), None
        spec = type(provider).capabilities[capability]
        if not self.budgets.try_spend(pid, spec.cost):
            return Attempt(pid, Outcome.NO_BUDGET), None
        method = getattr(provider, capability.method_name)
        try:
            async with asyncio.timeout(self.timeout):
                raw = await method(request)
            value = self._adapter(capability).validate_python(raw)
        except NotFoundError as exc:
            return Attempt(pid, Outcome.NOT_FOUND, str(exc)), None
        except RateLimitedError as exc:
            self.budgets.exhaust(pid)
            return Attempt(pid, Outcome.RATE_LIMITED, str(exc)), None
        except PlanRestrictedError as exc:
            # The key works; only this capability is outside the plan.
            self._restricted[(pid, capability)] = self._clock.now() + PLAN_RESTRICTED_TTL
            return Attempt(pid, Outcome.PLAN_RESTRICTED, str(exc)), None
        except AuthError as exc:
            self.breaker.trip(pid)
            return Attempt(pid, Outcome.AUTH_ERROR, str(exc)), None
        except TimeoutError:
            self.breaker.failure(pid)
            return Attempt(pid, Outcome.TIMEOUT), None
        except ValidationError as exc:
            log.warning("%s returned invalid %s data: %s", pid, capability.value, exc)
            self.breaker.failure(pid)
            return Attempt(pid, Outcome.INVALID_RESPONSE, "response failed schema validation"), None
        except ProviderError as exc:
            self.breaker.failure(pid)
            return Attempt(pid, Outcome.ERROR, f"{type(exc).__name__}: {exc}"), None
        except httpx.HTTPError as exc:  # its text may hold a URL with a key in it
            self.breaker.failure(pid)
            return Attempt(pid, Outcome.ERROR, f"Network error ({type(exc).__name__})"), None
        except Exception as exc:  # a bug in the plugin must not take the feature down
            log.exception("Unexpected error in provider %s (%s)", pid, capability.value)
            self.breaker.failure(pid)
            return Attempt(pid, Outcome.ERROR, f"{type(exc).__name__}"), None
        self.breaker.success(pid)
        return Attempt(pid, Outcome.OK), value

    def _adapter(self, capability: Capability) -> TypeAdapter[Any]:
        if capability not in self._adapters:
            self._adapters[capability] = TypeAdapter(capability.signature.response)
        return self._adapters[capability]

    def _delayed(self, provider_id: str, capability: Capability) -> bool:
        cls = self.registry.classes.get(provider_id)
        spec = cls.capabilities.get(capability) if cls else None
        return (
            spec is not None
            and spec.latency is not Latency.REALTIME
            and capability
            in {
                C.QUOTES_SNAPSHOT,
                C.QUOTES_STREAM,
                C.BARS_INTRADAY,
            }
        )


def _failure_message(provider: Provider, attempt: Attempt) -> str:
    """Plain-language text for Settings; plugin messages are written to be shown."""
    name = type(provider).display_name
    match attempt.outcome:
        case Outcome.RATE_LIMITED:
            return f"{name} rate limit reached; calls pause until it resets"
        case Outcome.AUTH_ERROR:
            return f"{name} rejected the key"
        case Outcome.TIMEOUT:
            return f"No answer from {name} in time"
        case Outcome.INVALID_RESPONSE:
            return f"{name} returned data in an unexpected format"
        case _ if ": " in attempt.detail:  # "ProviderError: <plugin message>"
            return attempt.detail.split(": ", 1)[1]
        case _ if attempt.detail.startswith("Network error"):
            return f"{name}: {attempt.detail[0].lower()}{attempt.detail[1:]}"
        case _:
            return f"{name} call failed ({attempt.detail or 'unknown error'})"
