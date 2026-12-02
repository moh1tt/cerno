# SPDX-License-Identifier: AGPL-3.0-or-later
"""Options analytics tests (OP-50): Black-Scholes and implied-move."""

from __future__ import annotations

import math
from datetime import date

import pytest

from cerno.quant.options import (
    bs_greeks,
    implied_move,
    implied_vol,
    smile_iv,
    tte_years,
)

# ---------------------------------------------------------------------------
# Black-Scholes
# ---------------------------------------------------------------------------


class TestBsGreeks:
    def test_atm_call_price_positive(self) -> None:
        g = bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert g.price > 0

    def test_atm_call_delta_near_half(self) -> None:
        g = bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert 0.5 < g.delta < 0.6  # call delta slightly above 0.5 for positive r

    def test_put_call_parity(self) -> None:
        S, K, T, r, sigma = 100.0, 100.0, 0.5, 0.045, 0.25  # noqa: N806
        call = bs_greeks(S, K, T, r, sigma, call=True)
        put = bs_greeks(S, K, T, r, sigma, call=False)
        assert call is not None and put is not None
        # C - P = S - K * exp(-r*T)
        lhs = call.price - put.price
        rhs = S - K * math.exp(-r * T)
        assert abs(lhs - rhs) < 1e-6

    def test_deep_itm_call_delta_near_one(self) -> None:
        g = bs_greeks(s=120, k=80, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert g.delta > 0.98

    def test_deep_otm_call_delta_near_zero(self) -> None:
        g = bs_greeks(s=80, k=120, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert g.delta < 0.02

    def test_put_delta_negative(self) -> None:
        g = bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.20, call=False)
        assert g is not None
        assert g.delta < 0

    def test_theta_negative_for_long_option(self) -> None:
        g = bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert g.theta < 0  # time decay

    def test_vega_positive(self) -> None:
        g = bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert g.vega > 0

    def test_gamma_positive(self) -> None:
        g = bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.20, call=True)
        assert g is not None
        assert g.gamma > 0

    def test_zero_tte_returns_none(self) -> None:
        assert bs_greeks(s=100, k=100, t=0.0, r=0.05, sigma=0.20) is None

    def test_zero_sigma_returns_none(self) -> None:
        assert bs_greeks(s=100, k=100, t=0.25, r=0.05, sigma=0.0) is None

    def test_hand_computed_call(self) -> None:
        # s=100, k=100, t=1, r=0, sigma=0.2 → price ≈ 7.965 (standard BS)
        g = bs_greeks(s=100, k=100, t=1.0, r=0.0, sigma=0.20, call=True)
        assert g is not None
        assert abs(g.price - 7.965) < 0.01


class TestImpliedVol:
    def test_round_trip(self) -> None:
        S, K, T, r, sigma = 100.0, 100.0, 0.5, 0.045, 0.25  # noqa: N806
        g = bs_greeks(S, K, T, r, sigma, call=True)
        assert g is not None
        recovered = implied_vol(g.price, S, K, T, r, call=True)
        assert recovered is not None
        assert abs(recovered - sigma) < 1e-4

    def test_negative_market_price_returns_none(self) -> None:
        assert implied_vol(-1.0, 100, 100, 0.5, 0.05) is None

    def test_zero_tte_returns_none(self) -> None:
        assert implied_vol(5.0, 100, 100, 0.0, 0.05) is None


class TestTteYears:
    def test_same_day(self) -> None:
        assert tte_years(date(2025, 1, 1), date(2025, 1, 1)) == 0.0

    def test_one_year(self) -> None:
        assert abs(tte_years(date(2025, 1, 1), date(2026, 1, 1)) - 1.0) < 0.003

    def test_past_expiry_clamps_to_zero(self) -> None:
        assert tte_years(date(2025, 6, 1), date(2025, 1, 1)) == 0.0


# ---------------------------------------------------------------------------
# Implied move  (methodology OP-50)
# ---------------------------------------------------------------------------


class TestImpliedMove:
    def test_basic(self) -> None:
        # straddle_mid = 5 + 4.8 = 9.8 / 2 (each side) = but formula is call_mid + put_mid
        # call_mid = (5+5.2)/2 = 5.1; put_mid = (4.6+5)/2 = 4.8 → straddle_mid = 9.9
        result = implied_move(
            spot=100.0,
            atm_call_bid=5.0,
            atm_call_ask=5.2,
            atm_put_bid=4.6,
            atm_put_ask=5.0,
        )
        assert result is not None
        assert result.straddle_mid == pytest.approx(9.9, abs=0.01)
        assert result.implied_move_pct == pytest.approx(9.9 / 100, abs=0.001)
        assert result.one_sigma_low == pytest.approx(100 * (1 - 9.9 / 100), abs=0.01)
        assert result.one_sigma_high == pytest.approx(100 * (1 + 9.9 / 100), abs=0.01)

    def test_zero_spot_returns_none(self) -> None:
        assert implied_move(0, 5, 5.2, 4.8, 5.0) is None

    def test_zero_bid_returns_none(self) -> None:
        assert implied_move(100, 0, 5.2, 4.8, 5.0) is None


# ---------------------------------------------------------------------------
# Smile  (demo dataset)
# ---------------------------------------------------------------------------


class TestSmileIv:
    def test_atm_is_sigma_atm(self) -> None:
        assert smile_iv(0.30, 100.0, 100.0) == pytest.approx(0.30)

    def test_otm_higher_than_atm(self) -> None:
        assert smile_iv(0.30, 100.0, 120.0) > 0.30
        assert smile_iv(0.30, 100.0, 80.0) > 0.30

    def test_symmetric_around_spot(self) -> None:
        up = smile_iv(0.30, 100.0, 110.0)
        down = smile_iv(0.30, 100.0, 90.909)  # same log-moneyness
        assert abs(up - down) < 0.001
