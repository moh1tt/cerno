# SPDX-License-Identifier: AGPL-3.0-or-later
"""IC (Information Coefficient) analysis engine (methodology §3).

IC = Spearman rank correlation of factor z-score at time t with forward return
at t+h (h = 5, 21, 63 trading days).  Returns IC series, mean, IC IR (mean/std),
and t-stat with Newey-West correction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from cerno.storage.duck import DuckDB

HORIZONS: list[int] = [5, 21, 63]
_NW_LAGS = 5  # Newey-West bandwidth for t-stat


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class ICPoint:
    date: str
    ic: float


@dataclass
class ICHorizon:
    horizon: int  # trading days
    series: list[ICPoint]
    mean_ic: float
    std_ic: float
    ic_ir: float  # mean / std
    t_stat: float  # Newey-West adjusted
    n_obs: int


@dataclass
class ICResult:
    factor: str
    horizons: list[ICHorizon] = field(default_factory=list)
    # Sub-metric or composite
    description: str = ""


# ---------------------------------------------------------------------------
# Statistics helpers
# ---------------------------------------------------------------------------


def _spearman(x: list[float], y: list[float]) -> float:
    """Spearman rank correlation between x and y (equal-length, no NaNs)."""
    n = len(x)
    if n < 4:
        return 0.0

    def _rank(v: list[float]) -> list[float]:
        indexed = sorted(enumerate(v), key=lambda t: t[1])
        ranks = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j < n - 1 and indexed[j + 1][1] == indexed[j][1]:
                j += 1
            avg_rank = (i + j) / 2.0 + 1
            for k in range(i, j + 1):
                ranks[indexed[k][0]] = avg_rank
            i = j + 1
        return ranks

    rx, ry = _rank(x), _rank(y)
    mean_rx = sum(rx) / n
    mean_ry = sum(ry) / n
    num = sum((rx[i] - mean_rx) * (ry[i] - mean_ry) for i in range(n))
    den_x = sum((rx[i] - mean_rx) ** 2 for i in range(n)) ** 0.5
    den_y = sum((ry[i] - mean_ry) ** 2 for i in range(n)) ** 0.5
    if den_x == 0 or den_y == 0:
        return 0.0
    return float(num / (den_x * den_y))


def _newey_west_tstat(series: list[float], lags: int = _NW_LAGS) -> float:
    """t-stat for the mean of a series with Newey-West variance adjustment."""
    n = len(series)
    if n < lags + 2:
        return 0.0
    mean = sum(series) / n
    # Variance: NW estimator
    gamma0 = sum((x - mean) ** 2 for x in series) / n
    nw_var = gamma0
    for lag in range(1, lags + 1):
        weight = 1 - lag / (lags + 1)
        gamma_l = sum((series[i] - mean) * (series[i - lag] - mean) for i in range(lag, n)) / n
        nw_var += 2 * weight * gamma_l
    se = (nw_var / n) ** 0.5
    if se == 0:
        return 0.0
    return float(mean / se)


# ---------------------------------------------------------------------------
# Main IC engine
# ---------------------------------------------------------------------------


def _load_factor_dates(duck: DuckDB, factor: str) -> list[date]:
    """Return sorted list of dates where factor scores exist."""
    with duck.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT date FROM factor_score WHERE factor = ? ORDER BY date",
            [factor],
        )
        return [row[0] for row in cur.fetchall()]


def _scores_on_date(duck: DuckDB, factor: str, d: date) -> dict[str, float]:
    """Return {security_id: z_score} for the given factor and date (via security join)."""
    with duck.cursor() as cur:
        cur.execute(
            """SELECT s.id, fs.z
               FROM factor_score fs
               JOIN security s ON s.issuer_id = fs.issuer_id
               WHERE fs.factor = ? AND fs.date = ?
                 AND fs.z IS NOT NULL AND s.active = TRUE""",
            [factor, d],
        )
        return {row[0]: float(row[1]) for row in cur.fetchall()}


def _batch_forward_returns(
    duck: DuckDB, security_ids: list[str], d: date, horizon: int
) -> dict[str, float]:
    """Compute forward returns (by security_id) in one DuckDB pass.

    bar_1d uses security_id (= security.id) and column 'c' for close.
    """
    if not security_ids:
        return {}

    ph = ",".join("?" * len(security_ids))
    with duck.cursor() as cur:
        cur.execute(
            f"""
            WITH before AS (
                SELECT security_id, c,
                       ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
                FROM bar_1d WHERE security_id IN ({ph}) AND date <= ?
            ),
            after AS (
                SELECT security_id, c,
                       ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date ASC) AS rn
                FROM bar_1d WHERE security_id IN ({ph}) AND date > ?
            )
            SELECT b.security_id, b.c AS now_price, a.c AS fwd_price
            FROM before b JOIN after a ON a.security_id = b.security_id
            WHERE b.rn = 1 AND a.rn = ?
            """,  # noqa: S608
            [*security_ids, d, *security_ids, d, horizon],
        )
        rows = cur.fetchall()

    result: dict[str, float] = {}
    for sec_id, now_price, fwd_price in rows:
        if now_price and now_price != 0 and fwd_price:
            result[sec_id] = float(fwd_price - now_price) / float(now_price)
    return result


def compute_ic(
    duck: DuckDB,
    factor: str,
    horizons: list[int] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> ICResult:
    """Compute IC series + summary stats for a factor across specified horizons."""
    if horizons is None:
        horizons = HORIZONS

    all_dates = _load_factor_dates(duck, factor)
    if start_date:
        all_dates = [d for d in all_dates if d >= start_date]
    if end_date:
        all_dates = [d for d in all_dates if d <= end_date]

    result = ICResult(factor=factor)

    for h in horizons:
        ic_series: list[ICPoint] = []
        for d in all_dates:
            scores = _scores_on_date(duck, factor, d)
            if not scores:
                continue
            security_ids = list(scores.keys())
            fwd_rets = _batch_forward_returns(duck, security_ids, d, h)
            pairs = [(scores[s], fwd_rets[s]) for s in security_ids if s in fwd_rets]
            if len(pairs) < 10:
                continue
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            ic = _spearman(xs, ys)
            ic_series.append(ICPoint(date=str(d), ic=round(ic, 6)))

        if not ic_series:
            result.horizons.append(
                ICHorizon(
                    horizon=h, series=[], mean_ic=0.0, std_ic=0.0, ic_ir=0.0, t_stat=0.0, n_obs=0
                )
            )
            continue

        ic_values = [p.ic for p in ic_series]
        n = len(ic_values)
        mean_ic = sum(ic_values) / n
        std_ic = (sum((v - mean_ic) ** 2 for v in ic_values) / max(n - 1, 1)) ** 0.5
        ic_ir = mean_ic / std_ic if std_ic > 0 else 0.0
        t_stat = _newey_west_tstat(ic_values)

        result.horizons.append(
            ICHorizon(
                horizon=h,
                series=ic_series,
                mean_ic=round(mean_ic, 6),
                std_ic=round(std_ic, 6),
                ic_ir=round(ic_ir, 4),
                t_stat=round(t_stat, 4),
                n_obs=n,
            )
        )

    return result
