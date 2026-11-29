# SPDX-License-Identifier: AGPL-3.0-or-later
"""Options analytics (methodology OP-50): Black-Scholes greeks and implied-move.

All functions are pure; no I/O.  Provider-fetched IVs are preferred; these functions
are used for the demo dataset and as a fallback when greeks are not in the feed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

# ---------------------------------------------------------------------------
# Black-Scholes
# ---------------------------------------------------------------------------

_SQRT2PI = math.sqrt(2 * math.pi)
_SQRT2 = math.sqrt(2)


def _nd(x: float) -> float:
    """Standard normal PDF."""
    return math.exp(-0.5 * x * x) / _SQRT2PI


def _nd_cdf(x: float) -> float:
    """Standard normal CDF via math.erfc."""
    return 0.5 * math.erfc(-x / _SQRT2)


@dataclass(frozen=True, slots=True)
class BSGreeks:
    price: float
    delta: float
    gamma: float
    theta: float    # per calendar day
    vega: float     # per 1% move in vol
    rho: float


def bs_greeks(
    s: float,  # spot
    k: float,  # strike
    t: float,  # time to expiry in years
    r: float,  # risk-free rate
    sigma: float,  # implied volatility (annualised)
    call: bool = True,
) -> BSGreeks | None:
    """Black-Scholes price + greeks.  Returns None when t <= 0 or sigma <= 0."""
    if t <= 0 or sigma <= 0 or s <= 0 or k <= 0:
        return None
    sqrt_t = math.sqrt(t)
    d1 = (math.log(s / k) + (r + 0.5 * sigma**2) * t) / (sigma * sqrt_t)
    d2 = d1 - sigma * sqrt_t
    nd1 = _nd(d1)
    if call:
        price = s * _nd_cdf(d1) - k * math.exp(-r * t) * _nd_cdf(d2)
        delta = _nd_cdf(d1)
        rho_val = k * t * math.exp(-r * t) * _nd_cdf(d2) / 100
    else:
        price = k * math.exp(-r * t) * _nd_cdf(-d2) - s * _nd_cdf(-d1)
        delta = _nd_cdf(d1) - 1
        rho_val = -k * t * math.exp(-r * t) * _nd_cdf(-d2) / 100
    gamma = nd1 / (s * sigma * sqrt_t)
    vega = s * nd1 * sqrt_t / 100  # per 1 vol point
    theta = (
        -(s * nd1 * sigma / (2 * sqrt_t))
        - r * k * math.exp(-r * t) * (_nd_cdf(d2) if call else _nd_cdf(-d2))
    ) / 365
    return BSGreeks(price, delta, gamma, theta, vega, rho_val)


def tte_years(today: date, expiry: date) -> float:
    """Calendar days from today to expiry as a year fraction."""
    days = (expiry - today).days
    return max(days, 0) / 365.0


# ---------------------------------------------------------------------------
# Implied volatility (bisection)
# ---------------------------------------------------------------------------

_IV_LO, _IV_HI = 1e-4, 20.0
_IV_TOL = 1e-6
_IV_ITER = 100


def implied_vol(
    market_price: float,
    s: float,
    k: float,
    t: float,
    r: float,
    call: bool = True,
) -> float | None:
    """Bisection IV solve.  Returns None when price is outside BS bounds or t <= 0."""
    if t <= 0 or market_price <= 0:
        return None
    intrinsic = max(s - k, 0) if call else max(k - s, 0)
    if market_price < intrinsic * 0.999:
        return None

    def price_at(sig: float) -> float:
        g = bs_greeks(s, k, t, r, sig, call)
        return g.price if g else 0.0

    lo, hi = _IV_LO, _IV_HI
    if price_at(hi) < market_price:
        return None
    for _ in range(_IV_ITER):
        mid = (lo + hi) / 2
        if price_at(mid) < market_price:
            lo = mid
        else:
            hi = mid
        if hi - lo < _IV_TOL:
            break
    return (lo + hi) / 2


# ---------------------------------------------------------------------------
# Implied move (OP-50)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImpliedMoveResult:
    straddle_mid: float
    spot: float
    implied_move_pct: float     # straddle_mid / spot
    one_sigma_low: float        # spot * (1 - implied_move_pct)
    one_sigma_high: float       # spot * (1 + implied_move_pct)


def implied_move(
    spot: float,
    atm_call_bid: float,
    atm_call_ask: float,
    atm_put_bid: float,
    atm_put_ask: float,
) -> ImpliedMoveResult | None:
    """ATM straddle mid / spot.  Returns None when any price is non-positive."""
    if any(p <= 0 for p in (spot, atm_call_bid, atm_call_ask, atm_put_bid, atm_put_ask)):
        return None
    call_mid = (atm_call_bid + atm_call_ask) / 2
    put_mid = (atm_put_bid + atm_put_ask) / 2
    straddle_mid = call_mid + put_mid
    pct = straddle_mid / spot
    return ImpliedMoveResult(
        straddle_mid=straddle_mid,
        spot=spot,
        implied_move_pct=pct,
        one_sigma_low=spot * (1 - pct),
        one_sigma_high=spot * (1 + pct),
    )


# ---------------------------------------------------------------------------
# Demo smile generator  (OP-45)
# ---------------------------------------------------------------------------

def smile_iv(sigma_atm: float, spot: float, strike: float) -> float:
    """Simple quadratic smile: sigma(K) = sigma_atm + 0.1 * |ln(K/S)|."""
    return sigma_atm + 0.1 * abs(math.log(strike / spot))
