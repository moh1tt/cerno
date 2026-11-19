# SPDX-License-Identifier: AGPL-3.0-or-later
from cerno.providers.circuit import CircuitBreaker, CircuitState
from tests.providers.fakes import FakeClock


def test_opens_after_five_consecutive_failures_for_five_minutes() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(clock=clock)
    for _ in range(4):
        breaker.failure("p")
    assert breaker.allow("p")
    breaker.failure("p")
    assert breaker.state("p") is CircuitState.OPEN
    assert not breaker.allow("p")
    clock.advance(minutes=4, seconds=59)
    assert not breaker.allow("p")
    clock.advance(seconds=1)
    assert breaker.state("p") is CircuitState.HALF_OPEN


def test_success_resets_the_count() -> None:
    breaker = CircuitBreaker(clock=FakeClock())
    for _ in range(4):
        breaker.failure("p")
    breaker.success("p")
    for _ in range(4):
        breaker.failure("p")
    assert breaker.state("p") is CircuitState.CLOSED


def test_half_open_allows_one_trial_then_closes_or_reopens() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(clock=clock)
    breaker.trip("p")
    clock.advance(minutes=5)
    assert breaker.allow("p")
    assert not breaker.allow("p")  # only one trial in flight
    breaker.failure("p")
    assert breaker.state("p") is CircuitState.OPEN

    clock.advance(minutes=5)
    assert breaker.allow("p")
    breaker.success("p")
    assert breaker.state("p") is CircuitState.CLOSED


def test_providers_are_independent() -> None:
    breaker = CircuitBreaker(clock=FakeClock())
    breaker.trip("a")
    assert not breaker.allow("a")
    assert breaker.allow("b")
