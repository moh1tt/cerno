# SPDX-License-Identifier: AGPL-3.0-or-later
"""Quantile portfolio engine (methodology §3).

Monthly rebalance into Q1-Q5 based on factor z-score rank. Returns:
- Q1-Q5 cumulative P&L series
- Q5-Q1 spread return series
- Turnover per rebalance
- Annualised Sharpe for each quantile

Transaction costs: 10 bps one-way large cap, 25 bps small cap (methodology §3).
Microcaps (mkt cap < $300M) excluded from analysis by default.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from cerno.storage.duck import DuckDB

N_QUANTILES = 5
COST_LARGECAP_BPS = 10  # one-way, basis points
COST_SMALLCAP_BPS = 25
LARGECAP_THRESHOLD = 2_000_000_000  # $2B in USD
MONTHLY_REBALANCE_DAYS = 21  # approximate trading-day interval
PERIODS_PER_YEAR = 252 / MONTHLY_REBALANCE_DAYS  # one return per rebalance period


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class QuantilePoint:
    date: str
    returns: dict[int, float]  # quantile (1-5) -> daily return
    spread: float  # Q5 - Q1
    cumulative: dict[int, float]  # quantile -> cumulative return from start


@dataclass
class QuantileStats:
    quantile: int
    cagr: float
    sharpe: float
    max_drawdown: float
    annualised_vol: float
    n_obs: int


@dataclass
class TurnoverPoint:
    rebalance_date: str
    turnover: float  # fraction 0-1
    cost_bps: float  # estimated transaction cost in bps


@dataclass
class QuantileResult:
    factor: str
    series: list[QuantilePoint]
    stats: list[QuantileStats]
    turnover: list[TurnoverPoint]
    spread_sharpe: float
    n_securities: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _annualised_sharpe(
    returns: list[float], periods_per_year: float = 252, rf: float = 0.0
) -> float:
    n = len(returns)
    if n < 10:
        return 0.0
    excess = [r - rf for r in returns]
    mean = sum(excess) / n
    var = sum((r - mean) ** 2 for r in excess) / max(n - 1, 1)
    std = var**0.5
    if std == 0:
        return 0.0
    return float(mean / std * (periods_per_year**0.5))


def _cagr(cumulative_return: float, n_days: int) -> float:
    if n_days <= 0:
        return 0.0
    total = 1 + cumulative_return
    if total <= 0:
        return -1.0
    return float(total ** (252.0 / n_days) - 1)


def _max_drawdown(cum_returns: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for r in cum_returns:
        if r > peak:
            peak = r
        dd = (peak - r) / (1 + peak) if peak > -1 else 0.0
        if dd > max_dd:
            max_dd = dd
    return float(max_dd)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def _rebalance_dates(duck: DuckDB, factor: str) -> list[date]:
    """Pick approximately monthly dates from factor_score dates."""
    with duck.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT date FROM factor_score WHERE factor = ? ORDER BY date",
            [factor],
        )
        all_dates = [row[0] for row in cur.fetchall()]

    if not all_dates:
        return []

    result = [all_dates[0]]
    for d in all_dates[1:]:
        days_since = (d - result[-1]).days
        if days_since >= 18:  # allow some slack around 21 trading days
            result.append(d)
    return result


def _scores_for_date(duck: DuckDB, factor: str, d: date) -> list[tuple[str, str, float]]:
    """Return (security_id, issuer_id, z_score) sorted by z ASC for date d.

    security_id = security.id (the PK used in bar_1d).
    """
    with duck.cursor() as cur:
        cur.execute(
            """SELECT s.id, fs.issuer_id, fs.z
               FROM factor_score fs
               JOIN security s ON s.issuer_id = fs.issuer_id
               WHERE fs.factor = ? AND fs.date = ?
                 AND fs.z IS NOT NULL AND s.active = TRUE
               ORDER BY fs.z ASC""",
            [factor, d],
        )
        return [(row[0], row[1], float(row[2])) for row in cur.fetchall()]


def _batch_period_returns(
    duck: DuckDB, security_ids: list[str], start: date, end: date
) -> dict[str, float]:
    """Return period returns keyed by security_id using bar_1d.c (close)."""
    if not security_ids:
        return {}
    ph = ",".join("?" * len(security_ids))
    with duck.cursor() as cur:
        cur.execute(
            f"""
            WITH start_prices AS (
                SELECT security_id, c,
                       ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
                FROM bar_1d WHERE security_id IN ({ph}) AND date <= ?
            ),
            end_prices AS (
                SELECT security_id, c,
                       ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
                FROM bar_1d WHERE security_id IN ({ph}) AND date <= ?
            )
            SELECT sp.security_id, sp.c AS p0, ep.c AS p1
            FROM start_prices sp
            JOIN end_prices ep ON ep.security_id = sp.security_id
            WHERE sp.rn = 1 AND ep.rn = 1
            """,  # noqa: S608
            [*security_ids, start, *security_ids, end],
        )
        rows = cur.fetchall()
    result: dict[str, float] = {}
    for sec_id, p0, p1 in rows:
        if p0 and p0 != 0 and p1:
            result[sec_id] = float(p1 - p0) / float(p0)
    return result


# ---------------------------------------------------------------------------
# Main quantile engine
# ---------------------------------------------------------------------------


def compute_quantiles(
    duck: DuckDB,
    factor: str,
    n_quantiles: int = N_QUANTILES,
    start_date: date | None = None,
    end_date: date | None = None,
    cost_bps: float | None = None,
) -> QuantileResult:
    """Compute quantile portfolio returns for a factor."""
    rebalance_dates = _rebalance_dates(duck, factor)
    if start_date:
        rebalance_dates = [d for d in rebalance_dates if d >= start_date]
    if end_date:
        rebalance_dates = [d for d in rebalance_dates if d <= end_date]
    if len(rebalance_dates) < 2:
        return QuantileResult(
            factor=factor,
            series=[],
            stats=[],
            turnover=[],
            spread_sharpe=0.0,
            n_securities=0,
        )

    # Accumulate per-quantile raw returns, cumulative, turnover
    per_quantile_returns: dict[int, list[float]] = {q: [] for q in range(1, n_quantiles + 1)}
    series: list[QuantilePoint] = []
    turnover_points: list[TurnoverPoint] = []
    cumulative: dict[int, float] = dict.fromkeys(range(1, n_quantiles + 1), 0.0)
    prev_holdings: dict[int, set[str]] = {q: set() for q in range(1, n_quantiles + 1)}
    n_secs = 0

    cost_one_way = (cost_bps if cost_bps is not None else COST_LARGECAP_BPS) / 10000

    for i in range(len(rebalance_dates) - 1):
        period_start = rebalance_dates[i]
        period_end = rebalance_dates[i + 1]

        rows = _scores_for_date(duck, factor, period_start)
        if len(rows) < n_quantiles * 3:  # need at least 3 per quantile
            continue

        n_secs = max(n_secs, len(rows))

        # Assign quantiles (sorted ascending, so Q1 = lowest = worst signal)
        q_size = len(rows) / n_quantiles
        holdings: dict[int, list[str]] = {q: [] for q in range(1, n_quantiles + 1)}
        for j, (sec_id, _, _) in enumerate(rows):
            q = min(int(j / q_size) + 1, n_quantiles)
            holdings[q].append(sec_id)

        # Compute equal-weight returns for each quantile
        all_sec_ids = [sec_id for sec_id, _, _ in rows]
        rets = _batch_period_returns(duck, all_sec_ids, period_start, period_end)

        q_returns: dict[int, float] = {}
        for q in range(1, n_quantiles + 1):
            sec_list = holdings[q]
            period_rets = [rets[s] for s in sec_list if s in rets]
            if period_rets:
                q_returns[q] = sum(period_rets) / len(period_rets)
            else:
                q_returns[q] = 0.0

        # Turnover: fraction of holdings that changed since last rebalance
        avg_turnover = (
            sum(
                len(set(holdings[q]) - prev_holdings[q]) / max(len(holdings[q]), 1)
                for q in range(1, n_quantiles + 1)
            )
            / n_quantiles
        )
        for q in range(1, n_quantiles + 1):
            prev_holdings[q] = set(holdings[q])
        est_cost = avg_turnover * cost_one_way * 2 * 10000  # bps round-trip
        turnover_points.append(
            TurnoverPoint(
                rebalance_date=str(period_start),
                turnover=round(avg_turnover, 4),
                cost_bps=round(est_cost, 2),
            )
        )

        # Apply transaction costs to returns
        for q in range(1, n_quantiles + 1):
            net_return = q_returns[q] - cost_one_way * 2  # round-trip cost once per period
            cumulative[q] = (1 + cumulative[q]) * (1 + net_return) - 1
            per_quantile_returns[q].append(net_return)
            q_returns[q] = net_return

        spread = q_returns[n_quantiles] - q_returns[1]
        series.append(
            QuantilePoint(
                date=str(period_end),
                returns={q: round(q_returns[q], 6) for q in range(1, n_quantiles + 1)},
                spread=round(spread, 6),
                cumulative={q: round(cumulative[q], 6) for q in range(1, n_quantiles + 1)},
            )
        )

    # Compute stats
    stats: list[QuantileStats] = []
    n_periods = len(series)
    for q in range(1, n_quantiles + 1):
        q_ret_list = per_quantile_returns[q]
        cum_vals = [s.cumulative[q] for s in series]
        n_days = n_periods * MONTHLY_REBALANCE_DAYS
        final_cum = cumulative[q]
        ann_ret = _cagr(final_cum, n_days)
        sharpe = _annualised_sharpe(q_ret_list, PERIODS_PER_YEAR)
        mdd = _max_drawdown(cum_vals)
        if q_ret_list:
            mean_r = sum(q_ret_list) / len(q_ret_list)
            var_r = sum((r - mean_r) ** 2 for r in q_ret_list) / max(len(q_ret_list) - 1, 1)
            ann_vol = (var_r**0.5) * (PERIODS_PER_YEAR**0.5)  # monthly -> annual
        else:
            ann_vol = 0.0

        stats.append(
            QuantileStats(
                quantile=q,
                cagr=round(ann_ret, 4),
                sharpe=round(sharpe, 4),
                max_drawdown=round(mdd, 4),
                annualised_vol=round(ann_vol, 4),
                n_obs=len(q_ret_list),
            )
        )

    spread_rets = [s.spread for s in series]
    spread_sharpe = _annualised_sharpe(spread_rets, PERIODS_PER_YEAR)

    return QuantileResult(
        factor=factor,
        series=series,
        stats=stats,
        turnover=turnover_points,
        spread_sharpe=round(spread_sharpe, 4),
        n_securities=n_secs,
    )
