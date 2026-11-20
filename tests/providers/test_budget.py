# SPDX-License-Identifier: AGPL-3.0-or-later
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cerno.core.paths import DataDir
from cerno.plugin_sdk import RateLimit, Window
from cerno.providers.budget import BudgetManager, window_end, window_start
from cerno.storage import open_storage
from tests.providers.fakes import FakeClock


@pytest.mark.parametrize(
    ("window", "expected_start", "expected_end"),
    [
        (Window.MINUTE, datetime(2026, 1, 31, 23, 59), datetime(2026, 2, 1, 0, 0)),
        (Window.HOUR, datetime(2026, 1, 31, 23, 0), datetime(2026, 2, 1, 0, 0)),
        (Window.DAY, datetime(2026, 1, 31), datetime(2026, 2, 1)),
        (Window.MONTH, datetime(2026, 1, 1), datetime(2026, 2, 1)),
    ],
)
def test_windows_are_utc_aligned(
    window: Window, expected_start: datetime, expected_end: datetime
) -> None:
    now = datetime(2026, 1, 31, 23, 59, 30, tzinfo=UTC)
    start = window_start(window, now)
    assert start == expected_start
    assert window_end(window, start) == expected_end


def test_december_month_window_rolls_into_next_year() -> None:
    assert window_end(Window.MONTH, datetime(2026, 12, 1)) == datetime(2027, 1, 1)


def test_minute_limit_resets_next_minute() -> None:
    clock = FakeClock(datetime(2026, 11, 18, 15, 0, 5, tzinfo=UTC))
    budgets = BudgetManager(clock=clock)
    budgets.register("finnhub", [RateLimit(60, Window.MINUTE)])
    assert all(budgets.try_spend("finnhub") for _ in range(60))
    assert not budgets.try_spend("finnhub")
    assert budgets.next_available("finnhub") == datetime(2026, 11, 18, 15, 1)
    clock.advance(seconds=55)
    assert budgets.try_spend("finnhub")


def test_all_windows_must_have_room_and_spend_is_atomic() -> None:
    clock = FakeClock()
    budgets = BudgetManager(clock=clock)
    budgets.register("fmp", [RateLimit(5, Window.MINUTE), RateLimit(8, Window.DAY)])
    assert all(budgets.try_spend("fmp") for _ in range(5))
    assert not budgets.try_spend("fmp")  # minute full
    clock.advance(minutes=1)
    assert budgets.try_spend("fmp", cost=3)  # day now at 8
    clock.advance(minutes=1)
    assert not budgets.try_spend("fmp")  # day cap reached even though minute is empty
    minute, day = budgets.usage("fmp")
    assert (minute.used, day.used) == (0, 8)
    clock.advance(days=1)
    assert budgets.can_spend("fmp")


def test_cost_larger_than_remaining_is_refused_without_partial_spend() -> None:
    budgets = BudgetManager(clock=FakeClock())
    budgets.register("p", [RateLimit(10, Window.MINUTE)])
    assert budgets.try_spend("p", cost=8)
    assert not budgets.try_spend("p", cost=3)
    assert budgets.usage("p")[0].used == 8


def test_unregistered_or_unlimited_provider_is_always_allowed() -> None:
    budgets = BudgetManager(clock=FakeClock())
    budgets.register("demo", [])
    assert budgets.try_spend("demo")
    assert budgets.try_spend("unknown")


def test_exhaust_marks_shortest_window_full() -> None:
    clock = FakeClock()
    budgets = BudgetManager(clock=clock)
    budgets.register("p", [RateLimit(100, Window.DAY), RateLimit(10, Window.MINUTE)])
    budgets.exhaust("p")
    assert not budgets.can_spend("p")
    clock.advance(minutes=1)
    assert budgets.can_spend("p")


def test_overrides_for_paid_plans() -> None:
    budgets = BudgetManager(clock=FakeClock(), overrides={"fmp": [RateLimit(3000, Window.MINUTE)]})
    budgets.register("fmp", [RateLimit(250, Window.DAY)])
    assert budgets.limits("fmp") == (RateLimit(3000, Window.MINUTE),)


def test_usage_survives_restart(tmp_path: Path) -> None:
    storage = open_storage(DataDir(tmp_path / "d"))
    clock = FakeClock()
    try:
        first = BudgetManager(storage.sessions, clock)
        first.register("fmp", [RateLimit(250, Window.DAY), RateLimit(5, Window.MINUTE)])
        for _ in range(4):
            assert first.try_spend("fmp")

        second = BudgetManager(storage.sessions, clock)
        second.register("fmp", [RateLimit(250, Window.DAY), RateLimit(5, Window.MINUTE)])
        assert [u.used for u in second.usage("fmp")] == [4, 4]

        clock.advance(days=1)
        third = BudgetManager(storage.sessions, clock)
        third.register("fmp", [RateLimit(250, Window.DAY)])
        assert third.usage("fmp")[0].used == 0
    finally:
        storage.close()
