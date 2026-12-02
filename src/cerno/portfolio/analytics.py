# SPDX-License-Identifier: AGPL-3.0-or-later
"""Portfolio analytics: performance, risk, allocation, factor exposure (PF-3..PF-6).

All functions gracefully return None / empty dicts when market data is unavailable
so the API never 500s on a cold install.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from typing import Any

from cerno.portfolio.positions import LedgerResult, Position
from cerno.storage.duck import DuckDB
from cerno.storage.models import Txn

# ---------------------------------------------------------------------------
# Price helpers
# ---------------------------------------------------------------------------

BENCH = "SPY"
_TRADING_DAYS = 252


def _get_prices(
    duck: DuckDB,
    tickers: Sequence[str],
    start: date,
    end: date,
) -> dict[str, dict[date, float]]:
    """Return {ticker: {date: adj_close}} for the requested tickers."""
    if not tickers:
        return {}
    placeholders = ",".join("?" * len(tickers))
    result: dict[str, dict[date, float]] = {t: {} for t in tickers}
    with duck.cursor() as cur:
        cur.execute(
            "SELECT s.ticker, b.date, COALESCE(b.adj_close, b.c)"  # noqa: S608
            " FROM bar_1d b JOIN security s ON s.id = b.security_id"
            f" WHERE s.ticker IN ({placeholders})"
            " AND b.date >= ? AND b.date <= ?"
            " ORDER BY s.ticker, b.date",
            [*tickers, start.isoformat(), end.isoformat()],
        )
        for ticker, bar_date, close in cur.fetchall():
            if close is not None:
                d_key = bar_date if isinstance(bar_date, date) else bar_date.date()
                result[ticker][d_key] = float(close)
    return result


def _daily_returns(prices: dict[date, float]) -> list[tuple[date, float]]:
    """Return (date, return) pairs sorted by date. Need ≥ 2 prices."""
    sorted_prices = sorted(prices.items())
    if len(sorted_prices) < 2:
        return []
    out = []
    for i in range(1, len(sorted_prices)):
        d, p = sorted_prices[i]
        prev = sorted_prices[i - 1][1]
        if prev and prev > 0:
            out.append((d, (p - prev) / prev))
    return out


def _portfolio_daily_values(
    txns: Sequence[Txn],
    prices: dict[str, dict[date, float]],
) -> list[tuple[date, float]]:
    """
    For each trading day, compute portfolio value = Σ(qty_i × price_i).
    Uses a simple "snapshot at close" method: replay txns up to each date.
    """
    if not txns or not prices:
        return []

    # Collect all dates where we have price data
    all_dates: set[date] = set()
    for ticker_prices in prices.values():
        all_dates.update(ticker_prices.keys())
    if not all_dates:
        return []

    min_txn_date = min(
        t.trade_date.date() if hasattr(t.trade_date, "date") else t.trade_date for t in txns
    )
    trading_dates = sorted(d for d in all_dates if d >= min_txn_date)
    if not trading_dates:
        return []

    # Sort transactions once
    sorted_txns = sorted(txns, key=lambda t: t.trade_date)
    txn_idx = 0
    n_txns = len(sorted_txns)

    # Running positions (avg cost method, same as positions.py)
    holdings: dict[str, float] = {}  # symbol → quantity
    cost: dict[str, float] = {}  # symbol → cost_basis

    result: list[tuple[date, float]] = []

    for d in trading_dates:
        # Apply all transactions up through end of this day
        while txn_idx < n_txns:
            txn = sorted_txns[txn_idx]
            txn_date = txn.trade_date.date() if hasattr(txn.trade_date, "date") else txn.trade_date
            if txn_date > d:
                break
            if txn.kind == "buy":
                holdings[txn.symbol] = holdings.get(txn.symbol, 0.0) + txn.quantity
                cost[txn.symbol] = cost.get(txn.symbol, 0.0) + txn.quantity * txn.price + txn.fees
            elif txn.kind == "sell":
                holdings[txn.symbol] = max(0.0, holdings.get(txn.symbol, 0.0) - txn.quantity)
                avg = cost.get(txn.symbol, 0.0) / max(holdings[txn.symbol] + txn.quantity, 1e-9)
                cost[txn.symbol] = avg * holdings[txn.symbol]
            elif txn.kind == "split":
                holdings[txn.symbol] = holdings.get(txn.symbol, 0.0) * txn.quantity
            txn_idx += 1

        # Compute portfolio value
        value = 0.0
        for symbol, qty in holdings.items():
            if qty > 1e-9 and symbol in prices:
                # Find the closest available price on or before this date
                ticker_prices = prices[symbol]
                if d in ticker_prices:
                    value += qty * ticker_prices[d]
                else:
                    # Use last available price
                    past = [p for pd, p in ticker_prices.items() if pd <= d]
                    if past:
                        value += qty * past[-1]
        result.append((d, value))

    return result


# ---------------------------------------------------------------------------
# Performance (PF-3)
# ---------------------------------------------------------------------------


def _max_drawdown(values: list[float]) -> float:
    if not values:
        return 0.0
    peak = values[0]
    mdd = 0.0
    for v in values:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (peak - v) / peak
            if dd > mdd:
                mdd = dd
    return mdd


def compute_performance(
    txns: Sequence[Txn],
    ledger: LedgerResult,
    duck: DuckDB,
    as_of: date | None = None,
) -> dict[str, Any]:
    """
    Returns:
      series: list of {date, portfolio, benchmark}
      summary: {total_return, bench_return, alpha, annualized_return, max_drawdown, sharpe}
    """
    if not txns or ledger.first_date is None:
        return {"series": [], "summary": {}}

    end = as_of or date.today()
    start = ledger.first_date.date() if hasattr(ledger.first_date, "date") else ledger.first_date

    # All tickers in portfolio + benchmark
    symbols = list({t.symbol for t in txns if t.kind in ("buy", "sell", "split", "dividend")})
    symbols_plus_bench = list({*symbols, BENCH})

    prices = _get_prices(duck, symbols_plus_bench, start, end)
    if not prices:
        return {"series": [], "summary": {}}

    pf_values = _portfolio_daily_values(txns, {s: prices.get(s, {}) for s in symbols})
    if not pf_values:
        return {"series": [], "summary": {}}

    bench_prices = prices.get(BENCH, {})

    # Build indexed series (base 100 on first date with both values)
    series: list[dict[str, Any]] = []
    pf_base: float | None = None
    bench_base: float | None = None

    for d, pf_val in pf_values:
        bench_price = bench_prices.get(d)
        if pf_base is None and pf_val > 0:
            pf_base = pf_val
        if bench_base is None and bench_price is not None:
            bench_base = bench_price

        point: dict[str, Any] = {
            "date": d.isoformat(),
            "portfolio": round((pf_val / pf_base) * 100, 4) if pf_base else None,
            "benchmark": (
                round((bench_price / bench_base) * 100, 4) if (bench_price and bench_base) else None
            ),
        }
        series.append(point)

    # Summary stats
    summary: dict[str, Any] = {}
    if pf_values and pf_base:
        final_pf = pf_values[-1][1]
        total_return = (final_pf / pf_base) - 1 if pf_base > 0 else 0.0
        days = max((pf_values[-1][0] - pf_values[0][0]).days, 1)
        ann_ret = (1 + total_return) ** (_TRADING_DAYS / days) - 1

        pf_returns = [r for _, r in _daily_returns(dict(pf_values))]
        pf_ret_mean = sum(pf_returns) / len(pf_returns) if pf_returns else 0.0
        pf_variance = (
            sum((r - pf_ret_mean) ** 2 for r in pf_returns) / len(pf_returns) if pf_returns else 0.0
        )
        vol = pf_variance**0.5 * math.sqrt(_TRADING_DAYS)
        mdd = _max_drawdown([v for _, v in pf_values])
        risk_free_daily = 0.05 / _TRADING_DAYS
        excess = [(r - risk_free_daily) for r in pf_returns]
        sharpe_num = sum(excess) / len(excess) if excess else 0.0
        sharpe_var = sum((r - sharpe_num) ** 2 for r in excess) / len(excess) if excess else 0.0
        sharpe_den = sharpe_var**0.5
        sharpe = (
            (sharpe_num / sharpe_den) * math.sqrt(_TRADING_DAYS) if sharpe_den > 1e-10 else None
        )

        summary["total_return"] = round(total_return, 6)
        summary["annualized_return"] = round(ann_ret, 6)
        summary["annual_vol"] = round(vol, 6)
        summary["max_drawdown"] = round(mdd, 6)
        summary["sharpe"] = round(sharpe, 4) if sharpe is not None else None
        summary["days"] = days

        if bench_prices and bench_base:
            bench_dates = sorted(bench_prices.keys())
            bench_start_v = bench_prices.get(bench_dates[0]) if bench_dates else None
            bench_end_v = bench_prices.get(bench_dates[-1]) if bench_dates else None
            if bench_start_v and bench_end_v and bench_start_v > 0:
                bench_return = bench_end_v / bench_start_v - 1
                summary["bench_return"] = round(bench_return, 6)
                summary["alpha"] = round(total_return - bench_return, 6)

    return {"series": series, "summary": summary}


# ---------------------------------------------------------------------------
# Risk (PF-6)
# ---------------------------------------------------------------------------


def compute_risk(
    txns: Sequence[Txn],
    duck: DuckDB,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Beta, vol, VaR/CVaR (historical), and per-position correlation."""
    if not txns:
        return {}

    end = as_of or date.today()
    dates = [t.trade_date.date() if hasattr(t.trade_date, "date") else t.trade_date for t in txns]
    start = min(dates)
    symbols = list({t.symbol for t in txns if t.kind in ("buy", "sell", "split", "dividend")})

    prices = _get_prices(duck, [*symbols, BENCH], start, end)
    if not prices:
        return {}

    pf_values = _portfolio_daily_values(txns, {s: prices.get(s, {}) for s in symbols})
    bench_prices = prices.get(BENCH, {})
    if not pf_values or not bench_prices:
        return {}

    pf_ret_map = dict(_daily_returns(dict(pf_values)))
    bench_ret_map = dict(_daily_returns(bench_prices))

    # Align dates
    common_dates = sorted(set(pf_ret_map) & set(bench_ret_map))
    if len(common_dates) < 20:
        return {}

    r_p = [pf_ret_map[d] for d in common_dates]
    r_b = [bench_ret_map[d] for d in common_dates]
    n = len(r_p)

    mu_p = sum(r_p) / n
    mu_b = sum(r_b) / n
    cov_pb = sum((r_p[i] - mu_p) * (r_b[i] - mu_b) for i in range(n)) / (n - 1)
    var_b = sum((r_b[i] - mu_b) ** 2 for i in range(n)) / (n - 1)
    beta = cov_pb / var_b if var_b > 1e-12 else None

    var_p = sum((r - mu_p) ** 2 for r in r_p) / (n - 1)
    annual_vol = math.sqrt(var_p) * math.sqrt(_TRADING_DAYS)

    sorted_r = sorted(r_p)
    idx_95 = max(0, int(0.05 * n) - 1)
    idx_99 = max(0, int(0.01 * n) - 1)
    var_95 = -sorted_r[idx_95]
    var_99 = -sorted_r[idx_99]
    cvar_95 = -sum(sorted_r[: idx_95 + 1]) / (idx_95 + 1) if idx_95 >= 0 else var_95

    out: dict[str, Any] = {
        "annual_vol": round(annual_vol, 6),
        "beta": round(beta, 4) if beta is not None else None,
        "var_95": round(var_95, 6),
        "var_99": round(var_99, 6),
        "cvar_95": round(cvar_95, 6),
        "n_days": n,
    }

    # Per-symbol returns for correlation matrix (top 10 by weight or count)
    sym_prices = {s: prices.get(s, {}) for s in symbols if prices.get(s)}
    if len(sym_prices) >= 2:
        sym_returns: dict[str, list[float]] = {}
        for sym, sp in sym_prices.items():
            rets = dict(_daily_returns(sp))
            if len(rets) >= 20:
                sym_returns[sym] = [rets.get(d, 0.0) for d in common_dates]
        if len(sym_returns) >= 2:
            syms = list(sym_returns)[:10]
            corr: list[list[float]] = []
            for i in range(len(syms)):
                row = []
                ri = sym_returns[syms[i]]
                mu_i = sum(ri) / len(ri)
                for j in range(len(syms)):
                    rj = sym_returns[syms[j]]
                    mu_j = sum(rj) / len(rj)
                    if i == j:
                        row.append(1.0)
                    else:
                        nn = min(len(ri), len(rj))
                        denom = max(nn - 1, 1)
                        cov = sum((ri[k] - mu_i) * (rj[k] - mu_j) for k in range(nn)) / denom
                        std_i = math.sqrt(sum((ri[k] - mu_i) ** 2 for k in range(nn)) / denom)
                        std_j = math.sqrt(sum((rj[k] - mu_j) ** 2 for k in range(nn)) / denom)
                        rho = cov / (std_i * std_j) if std_i > 1e-12 and std_j > 1e-12 else 0.0
                        row.append(round(rho, 4))
                corr.append(row)
            out["correlation"] = {"symbols": syms, "matrix": corr}

    return out


# ---------------------------------------------------------------------------
# Allocation (PF-4)
# ---------------------------------------------------------------------------


def compute_allocation(
    positions: dict[str, Position],
    duck: DuckDB,
) -> dict[str, Any]:
    """Group open positions by sector and market-cap bucket."""
    if not positions:
        return {}

    tickers = list(positions.keys())
    placeholders = ",".join("?" * len(tickers))

    # Pull sector + mkt_cap + current price from screen_row
    with duck.cursor() as cur:
        cur.execute(
            "SELECT ticker, sector, mkt_cap, price"  # noqa: S608
            f" FROM screen_row WHERE ticker IN ({placeholders})",
            tickers,
        )
        rows = {r[0]: {"sector": r[1], "mkt_cap": r[2], "price": r[3]} for r in cur.fetchall()}

    total_mv = 0.0
    pos_mv: dict[str, float] = {}
    for ticker, pos in positions.items():
        price = rows.get(ticker, {}).get("price") or 0.0
        mv = pos.quantity * float(price) if price else pos.cost_basis
        pos_mv[ticker] = mv
        total_mv += mv

    if total_mv <= 0:
        return {}

    # By sector
    sectors: dict[str, float] = {}
    for ticker, mv in pos_mv.items():
        sector = rows.get(ticker, {}).get("sector") or "Unknown"
        sectors[sector] = sectors.get(sector, 0.0) + mv
    sector_alloc = sorted(
        [
            {"sector": s, "value": round(v, 2), "weight": round(v / total_mv, 6)}
            for s, v in sectors.items()
        ],
        key=lambda x: float(x["weight"]),  # type: ignore[arg-type]
        reverse=True,
    )

    # By market cap bucket
    def _cap_bucket(mkt_cap: float | None) -> str:
        if not mkt_cap:
            return "Unknown"
        if mkt_cap >= 200e9:
            return "Mega-cap (>$200B)"
        if mkt_cap >= 10e9:
            return "Large-cap ($10-200B)"
        if mkt_cap >= 2e9:
            return "Mid-cap ($2-10B)"
        if mkt_cap >= 300e6:
            return "Small-cap ($300M-2B)"
        return "Micro-cap (<$300M)"

    cap_buckets: dict[str, float] = {}
    for ticker, mv in pos_mv.items():
        mkt_cap = rows.get(ticker, {}).get("mkt_cap")
        bucket = _cap_bucket(mkt_cap)
        cap_buckets[bucket] = cap_buckets.get(bucket, 0.0) + mv
    cap_alloc = sorted(
        [
            {"bucket": b, "value": round(v, 2), "weight": round(v / total_mv, 6)}
            for b, v in cap_buckets.items()
        ],
        key=lambda x: float(x["weight"]),  # type: ignore[arg-type]
        reverse=True,
    )

    return {
        "total_market_value": round(total_mv, 2),
        "by_sector": sector_alloc,
        "by_cap": cap_alloc,
    }


# ---------------------------------------------------------------------------
# Factor exposure (PF-5)
# ---------------------------------------------------------------------------

_FACTORS = ["cerno_score", "momentum_pct", "quality_pct", "value_pct", "growth_pct"]


def compute_factor_exposure(
    positions: dict[str, Position],
    duck: DuckDB,
) -> dict[str, Any]:
    """Holdings-weighted average of factor z-scores from screen_row."""
    if not positions:
        return {}

    tickers = list(positions.keys())
    placeholders = ",".join("?" * len(tickers))
    factor_cols = ", ".join(_FACTORS)

    with duck.cursor() as cur:
        cur.execute(
            f"SELECT ticker, price, {factor_cols}"  # noqa: S608
            f" FROM screen_row WHERE ticker IN ({placeholders})",
            tickers,
        )
        rows = {r[0]: dict(zip(["price", *_FACTORS], r[1:], strict=False)) for r in cur.fetchall()}

    total_mv = 0.0
    pos_mv: dict[str, float] = {}
    for ticker, pos in positions.items():
        price = rows.get(ticker, {}).get("price") or 0.0
        mv = pos.quantity * float(price) if price else pos.cost_basis
        pos_mv[ticker] = mv
        total_mv += mv

    if total_mv <= 0:
        return {}

    weighted: dict[str, float] = dict.fromkeys(_FACTORS, 0.0)
    covered_mv = 0.0
    per_ticker: list[dict[str, Any]] = []

    for ticker, mv in pos_mv.items():
        w = mv / total_mv
        ticker_row = rows.get(ticker, {})
        factors_available = {f: ticker_row.get(f) for f in _FACTORS}
        if any(v is not None for v in factors_available.values()):
            covered_mv += mv
            for f, v in factors_available.items():
                if v is not None:
                    weighted[f] += w * float(v)
        per_ticker.append(
            {
                "ticker": ticker,
                "weight": round(w, 6),
                **{
                    f: round(float(v), 2) if v is not None else None
                    for f, v in factors_available.items()
                },
            }
        )

    return {
        "coverage": round(covered_mv / total_mv, 4) if total_mv > 0 else 0.0,
        "weighted": {f: round(v, 2) if weighted[f] > 0 else None for f, v in weighted.items()},
        "holdings": sorted(per_ticker, key=lambda x: x["weight"], reverse=True),
    }
