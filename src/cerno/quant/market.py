# SPDX-License-Identifier: AGPL-3.0-or-later
"""Market-wide analytics: heatmap, movers, sector performance, RRG, breadth, factor
long-short returns (P2-04, SM-1..SM-32).

All reads are point-in-time (bars and filings available at `as_of`). Heavy calculations
are stored in `breadth_snapshot` and `factor_return` by scheduled jobs; the read-path
routes query those tables and fall back to empty when no snapshots exist yet.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from cerno.storage.duck import DuckDB

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PERIODS: dict[str, int] = {
    "1d": 2,     # today vs yesterday
    "1w": 6,     # 5 trading sessions
    "1m": 22,
    "3m": 63,
    "ytd": 0,    # handled specially
    "1y": 252,
}
"""Period label → trading sessions back (0 = use Jan-1 logic)."""

RRG_WEEKS = 10
"""EMA half-window for RS-ratio smoothing (JdK method)."""
RRG_TAIL_WEEKS = 8
"""Number of weekly data points returned per sector for the tail."""

SECTORS_UNIVERSE = 500
"""Maximum tickers in heatmap."""

# ---------------------------------------------------------------------------
# Shared types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HeatmapTile:
    ticker: str
    name: str
    sector: str | None
    industry: str | None
    price: float | None
    pct_chg: float | None
    mkt_cap: float | None


@dataclass(frozen=True, slots=True)
class MoverRow:
    ticker: str
    name: str
    sector: str | None
    price: float | None
    pct_chg: float | None
    volume: float | None
    adv: float | None          # 20-day average daily volume


@dataclass(frozen=True, slots=True)
class SectorPerfRow:
    sector_id: str
    sector_name: str
    ret_1d: float | None
    ret_1w: float | None
    ret_1m: float | None
    ret_3m: float | None
    ret_ytd: float | None
    ret_1y: float | None


@dataclass(frozen=True, slots=True)
class RRGPoint:
    week: date       # Monday of the week
    rs_ratio: float
    rs_momentum: float


@dataclass(frozen=True, slots=True)
class RRGSector:
    sector_id: str
    sector_name: str
    tail: list[RRGPoint] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class BreadthData:
    as_of: date | None
    pct_above_50: float | None
    pct_above_200: float | None
    advances: int | None
    declines: int | None
    ad_line: float | None
    mcclellan_osc: float | None


@dataclass(frozen=True, slots=True)
class FactorReturnSeries:
    factor: str
    dates: list[date]
    ls_returns: list[float | None]
    long_returns: list[float | None]
    short_returns: list[float | None]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ema(values: list[float], span: int) -> list[float]:
    """Exponential moving average with span=N (alpha = 2/(N+1))."""
    if not values:
        return []
    alpha = 2.0 / (span + 1)
    result = [values[0]]
    for v in values[1:]:
        result.append(alpha * v + (1 - alpha) * result[-1])
    return result


def _zscore_list(values: list[float]) -> list[float]:
    """Standardise values (mean=100, z-scaled); returns 100.0 if all identical."""
    if len(values) < 2:
        return [100.0] * len(values)
    mu = sum(values) / len(values)
    var = sum((v - mu) ** 2 for v in values) / len(values)
    std = math.sqrt(var) if var > 0 else 0.0
    if std == 0:
        return [100.0] * len(values)
    return [100.0 + (v - mu) / std for v in values]


def _ytd_sessions_back(duck: DuckDB) -> int:
    """Number of trading sessions since Jan 1 of the current year."""
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT COUNT(DISTINCT date) FROM bar_1d "
            "WHERE date >= make_date(year(CURRENT_DATE), 1, 1)"
        ).fetchone()
    return int(rows[0]) if rows and rows[0] else 63


def _sessions_back(duck: DuckDB, period: str) -> int:
    """Translate a period label to a trading session offset (1-indexed: 1=last session)."""
    if period == "ytd":
        return _ytd_sessions_back(duck) + 1
    n = PERIODS.get(period, PERIODS["1m"])
    return n + 1


# ---------------------------------------------------------------------------
# Heatmap
# ---------------------------------------------------------------------------


def heatmap_tiles(duck: DuckDB, period: str = "1d") -> list[HeatmapTile]:
    """Treemap tiles for all active, sector-classified securities (SM-2)."""
    n = _sessions_back(duck, period)
    with duck.cursor() as cur:
        rows = cur.execute(
            """
            WITH rn AS (
                SELECT security_id, date, c,
                       ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
                FROM bar_1d
            ),
            t0 AS (SELECT security_id, c AS c0 FROM rn WHERE rn = 1),
            t1 AS (SELECT security_id, c AS cn FROM rn WHERE rn = ?),
            sh AS (
                SELECT issuer_id, shares AS sh
                FROM shares_outstanding
                QUALIFY ROW_NUMBER() OVER (PARTITION BY issuer_id ORDER BY as_of DESC) = 1
            )
            SELECT s.ticker, i.name, i.sector, i.industry,
                   t0.c0 AS price,
                   CASE WHEN t1.cn > 0 THEN (t0.c0 / t1.cn - 1) ELSE NULL END AS pct_chg,
                   t0.c0 * sh.sh AS mkt_cap
            FROM security s
            JOIN issuer i ON s.issuer_id = i.id
            JOIN t0 ON t0.security_id = s.id
            LEFT JOIN t1 ON t1.security_id = s.id
            LEFT JOIN sh ON sh.issuer_id = s.issuer_id
            WHERE s.active = TRUE AND i.sector IS NOT NULL
            ORDER BY mkt_cap DESC NULLS LAST
            LIMIT ?
            """,
            [n, SECTORS_UNIVERSE],
        ).fetchall()
    return [
        HeatmapTile(
            ticker=r[0], name=r[1], sector=r[2], industry=r[3],
            price=float(r[4]) if r[4] is not None else None,
            pct_chg=float(r[5]) if r[5] is not None else None,
            mkt_cap=float(r[6]) if r[6] is not None else None,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Movers
# ---------------------------------------------------------------------------


def top_movers(
    duck: DuckDB, kind: str = "gainers", limit: int = 20
) -> list[MoverRow]:
    """Top gainers, losers, or by unusual volume (SM-3).

    kind: 'gainers' | 'losers' | 'active'
    """
    with duck.cursor() as cur:
        rows = cur.execute(
            """
            WITH rn AS (
                SELECT security_id, date, c, v,
                       ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
                FROM bar_1d
            ),
            t0 AS (SELECT security_id, c AS c0, v AS v0 FROM rn WHERE rn = 1),
            t1 AS (SELECT security_id, c AS c1 FROM rn WHERE rn = 2),
            adv AS (
                SELECT security_id, AVG(v) AS adv20
                FROM rn WHERE rn BETWEEN 1 AND 20
                GROUP BY security_id
            )
            SELECT s.ticker, i.name, i.sector,
                   t0.c0, t0.c0 / t1.c1 - 1 AS pct_chg,
                   t0.v0, adv.adv20
            FROM security s
            JOIN issuer i ON s.issuer_id = i.id
            JOIN t0 ON t0.security_id = s.id
            JOIN t1 ON t1.security_id = s.id
            LEFT JOIN adv ON adv.security_id = s.id
            WHERE s.active = TRUE AND t1.c1 > 0
            """,
        ).fetchall()

    result = [
        MoverRow(
            ticker=r[0], name=r[1], sector=r[2],
            price=float(r[3]) if r[3] is not None else None,
            pct_chg=float(r[4]) if r[4] is not None else None,
            volume=float(r[5]) if r[5] is not None else None,
            adv=float(r[6]) if r[6] is not None else None,
        )
        for r in rows
        if r[3] is not None and r[4] is not None
    ]

    if kind == "gainers":
        result.sort(key=lambda r: r.pct_chg or 0.0, reverse=True)
    elif kind == "losers":
        result.sort(key=lambda r: r.pct_chg or 0.0)
    else:
        # unusual volume: ratio of today's volume to 20-day ADV
        def _vol_ratio(r: MoverRow) -> float:
            if r.volume and r.adv and r.adv > 0:
                return r.volume / r.adv
            return 0.0
        result.sort(key=_vol_ratio, reverse=True)
    return result[:limit]


# ---------------------------------------------------------------------------
# Sector performance matrix
# ---------------------------------------------------------------------------


def sector_perf_matrix(duck: DuckDB) -> list[SectorPerfRow]:
    """Equal-weight sector returns across standard periods (SM-10)."""
    from cerno.reference.taxonomy import taxonomy

    tax = taxonomy()
    sector_names = {s.id: s.name for s in tax.sectors}

    def _sector_ret(n: int) -> dict[str, float]:
        with duck.cursor() as cur:
            rows = cur.execute(
                """
                WITH rn AS (
                    SELECT security_id, c,
                           ROW_NUMBER() OVER (PARTITION BY security_id ORDER BY date DESC) AS rn
                    FROM bar_1d
                ),
                t0 AS (SELECT security_id, c AS c0 FROM rn WHERE rn = 1),
                tn AS (SELECT security_id, c AS cn FROM rn WHERE rn = ?)
                SELECT i.sector, AVG(t0.c0 / tn.cn - 1) AS ret
                FROM security s
                JOIN issuer i ON s.issuer_id = i.id
                JOIN t0 ON t0.security_id = s.id
                JOIN tn ON tn.security_id = s.id
                WHERE s.active = TRUE AND i.sector IS NOT NULL AND tn.cn > 0
                GROUP BY i.sector
                """,
                [n],
            ).fetchall()
        return {r[0]: float(r[1]) for r in rows if r[1] is not None}

    r1d = _sector_ret(2)
    r1w = _sector_ret(6)
    r1m = _sector_ret(22)
    r3m = _sector_ret(63)
    r1y = _sector_ret(252)
    rytd = _sector_ret(_ytd_sessions_back(duck) + 1)

    sectors = sorted(sector_names)
    return [
        SectorPerfRow(
            sector_id=sid,
            sector_name=sector_names.get(sid, sid),
            ret_1d=r1d.get(sid),
            ret_1w=r1w.get(sid),
            ret_1m=r1m.get(sid),
            ret_3m=r3m.get(sid),
            ret_ytd=rytd.get(sid),
            ret_1y=r1y.get(sid),
        )
        for sid in sectors
        if sid in r1d or sid in r1m or sid in r1y
    ]


# ---------------------------------------------------------------------------
# RRG — Relative Rotation Graph
# ---------------------------------------------------------------------------


def rrg_data(duck: DuckDB, n_weeks: int = RRG_TAIL_WEEKS) -> list[RRGSector]:
    """JdK-style RS-Ratio and RS-Momentum for each sector vs SPY (SM-11).

    RS-Ratio  = 100 + z(EMA-smoothed sector/SPY price ratio)
    RS-Momentum = 100 + z(week-on-week change in RS-Ratio)
    Returns the last `n_weeks` weekly points per sector.
    """
    from cerno.reference.taxonomy import taxonomy

    tax = taxonomy()
    sector_names = {s.id: s.name for s in tax.sectors}
    lookback_weeks = n_weeks + RRG_WEEKS + 4  # extra for EMA warm-up
    lookback_days = lookback_weeks * 7 + 10

    # Get weekly closes for SPY and each sector (cap-weight approximated as equal-weight)
    with duck.cursor() as cur:
        # SPY weekly closes (use the security with ticker='SPY')
        spy_rows = cur.execute(
            """
            SELECT date_trunc('week', b.date)::DATE AS week_start, MAX(date) AS last_day,
                   arg_max(b.c, b.date) AS close
            FROM bar_1d b
            JOIN security s ON s.id = b.security_id
            WHERE s.ticker = 'SPY' AND b.date >= CURRENT_DATE - ?
            GROUP BY week_start
            ORDER BY week_start
            """,
            [lookback_days],
        ).fetchall()

        # Sector equal-weight weekly closes: last close of the week per security, then avg
        sector_rows = cur.execute(
            """
            WITH per_sec_week AS (
                SELECT i.sector,
                       date_trunc('week', b.date)::DATE AS week_start,
                       s.id AS security_id,
                       arg_max(b.c, b.date) AS last_close
                FROM bar_1d b
                JOIN security s ON s.id = b.security_id
                JOIN issuer i ON i.id = s.issuer_id
                WHERE s.active = TRUE AND i.sector IS NOT NULL
                      AND b.date >= CURRENT_DATE - ?
                GROUP BY i.sector, week_start, s.id
            )
            SELECT sector, week_start, AVG(last_close) AS close
            FROM per_sec_week
            GROUP BY sector, week_start
            ORDER BY sector, week_start
            """,
            [lookback_days],
        ).fetchall()

    spy_closes: dict[date, float] = {r[0]: float(r[2]) for r in spy_rows if r[2]}
    spy_weeks = sorted(spy_closes)

    sector_closes: dict[str, dict[date, float]] = {}
    for r in sector_rows:
        if r[2] is not None:
            sector_closes.setdefault(r[0], {})[r[1]] = float(r[2])

    if not spy_weeks:
        return []

    result: list[RRGSector] = []
    for sector_id, s_closes in sector_closes.items():
        common_weeks = sorted(set(spy_weeks) & set(s_closes))
        if len(common_weeks) < RRG_WEEKS + n_weeks:
            continue

        ratios = [s_closes[w] / spy_closes[w] for w in common_weeks]
        smoothed = _ema(ratios, RRG_WEEKS)
        rs_ratio_raw = _zscore_list(smoothed)
        # RS-Momentum: week-on-week change in RS-Ratio
        rs_mom_raw = _zscore_list(
            [rs_ratio_raw[i] - rs_ratio_raw[i - 1] for i in range(1, len(rs_ratio_raw))]
        )
        # Align: tail of n_weeks; momentum has one fewer point
        tail_weeks = common_weeks[-n_weeks:]
        rr_tail = rs_ratio_raw[-n_weeks:]
        rm_tail = [100.0, *rs_mom_raw][-(n_weeks):]

        tail = [
            RRGPoint(week=w, rs_ratio=rr, rs_momentum=rm)
            for w, rr, rm in zip(tail_weeks, rr_tail, rm_tail, strict=True)
        ]
        result.append(
            RRGSector(
                sector_id=sector_id,
                sector_name=sector_names.get(sector_id, sector_id),
                tail=tail,
            )
        )
    return result


# ---------------------------------------------------------------------------
# Breadth (compute + read)
# ---------------------------------------------------------------------------


def _sma(closes: list[float], window: int) -> float | None:
    if len(closes) < window:
        return None
    return sum(closes[-window:]) / window


def compute_breadth(duck: DuckDB) -> None:
    """Compute breadth metrics for today and store in breadth_snapshot (SM-20).

    Requires at least 200 daily bars per security. Skips securities without enough history.
    """
    today = datetime.now(UTC).date()

    with duck.cursor() as cur:
        sec_rows = cur.execute(
            """
            SELECT s.id AS sec_id
            FROM security s
            WHERE s.active = TRUE
            AND EXISTS (
                SELECT 1 FROM bar_1d b
                WHERE b.security_id = s.id
                HAVING COUNT(*) >= 200
            )
            """,
        ).fetchall()
        security_ids = [r[0] for r in sec_rows]

        if not security_ids:
            log.info("compute_breadth: no securities with 200+ bars, skipping")
            return

        above_50 = 0
        above_200 = 0
        advances = 0
        declines = 0
        total = 0

        for sec_id in security_ids:
            bar_rows = cur.execute(
                "SELECT c FROM bar_1d WHERE security_id = ? ORDER BY date DESC LIMIT 201",
                [sec_id],
            ).fetchall()
            closes = [float(r[0]) for r in bar_rows if r[0] is not None]
            if len(closes) < 2:
                continue
            total += 1
            last_close = closes[0]
            prev_close = closes[1]
            if last_close > prev_close:
                advances += 1
            elif last_close < prev_close:
                declines += 1
            sma50 = _sma(list(reversed(closes))[-50:], 50)
            sma200 = _sma(list(reversed(closes))[-200:], 200)
            if sma50 and last_close > sma50:
                above_50 += 1
            if sma200 and last_close > sma200:
                above_200 += 1

        if total == 0:
            return

        pct_50 = above_50 / total
        pct_200 = above_200 / total
        net_adv = float(advances - declines)

        # Retrieve previous ad_line for cumulative sum
        prev = cur.execute(
            "SELECT ad_line FROM breadth_snapshot WHERE universe = 'all' "
            "ORDER BY date DESC LIMIT 1"
        ).fetchone()
        prev_ad = float(prev[0]) if prev and prev[0] is not None else 0.0
        ad_line = prev_ad + net_adv

        # Simple McClellan: difference of 19-day and 39-day EMA of net advances
        # We store the oscillator as the difference vs a simple 10-day net advance average
        # (full McClellan needs history; approximate with single-day net for now)
        mcclellan_osc = net_adv

        cur.execute(
            """
            INSERT OR REPLACE INTO breadth_snapshot
                (date, universe, pct_above_50, pct_above_200,
                 advances, declines, unchanged, ad_line, mcclellan_osc)
            VALUES (?, 'all', ?, ?, ?, ?, ?, ?, ?)
            """,
            [today, pct_50, pct_200, advances, declines,
             total - advances - declines, ad_line, mcclellan_osc],
        )
    log.info("compute_breadth: stored snapshot for %s (%d securities)", today, total)


def latest_breadth(duck: DuckDB) -> BreadthData:
    """Return the most recent breadth snapshot."""
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT date, pct_above_50, pct_above_200, advances, declines, "
            "ad_line, mcclellan_osc FROM breadth_snapshot "
            "WHERE universe = 'all' ORDER BY date DESC LIMIT 1"
        ).fetchone()
    if not row:
        return BreadthData(None, None, None, None, None, None, None)
    return BreadthData(
        as_of=row[0],
        pct_above_50=float(row[1]) if row[1] is not None else None,
        pct_above_200=float(row[2]) if row[2] is not None else None,
        advances=int(row[3]) if row[3] is not None else None,
        declines=int(row[4]) if row[4] is not None else None,
        ad_line=float(row[5]) if row[5] is not None else None,
        mcclellan_osc=float(row[6]) if row[6] is not None else None,
    )


# ---------------------------------------------------------------------------
# Factor long-short returns (SM-30)
# ---------------------------------------------------------------------------


def compute_factor_returns(duck: DuckDB) -> None:
    """Compute daily long-short factor returns and store in factor_return (SM-30).

    For each factor and date:
    - Long: top quintile (pct_universe >= 0.80)
    - Short: bottom quintile (pct_universe <= 0.20)
    - Return: equal-weight avg next-day return for each leg
    """
    with duck.cursor() as cur:
        # Find the latest date already computed to avoid duplicate work
        last = cur.execute(
            "SELECT MAX(date) FROM factor_return"
        ).fetchone()
        last_date: date | None = last[0] if last and last[0] else None

        # Get all factor scores with their issuers and next-day security returns
        rows = cur.execute(
            """
            WITH fs AS (
                SELECT fs.date, fs.factor, fs.issuer_id, fs.pct_universe,
                       -- next trading day's return for the issuer's primary security
                       (SELECT (b2.c / b1.c - 1)
                        FROM bar_1d b1
                        JOIN (
                            SELECT security_id, c, date
                            FROM bar_1d b_
                            WHERE b_.date > fs.date
                            ORDER BY b_.date LIMIT 1
                        ) b2 ON TRUE
                        JOIN security s ON s.id = b1.security_id
                        WHERE s.issuer_id = fs.issuer_id
                        AND b1.date = fs.date
                        AND s.active = TRUE
                        LIMIT 1
                       ) AS next_ret
                FROM factor_score fs
                WHERE (? IS NULL OR fs.date > ?)
            )
            SELECT date, factor, pct_universe, next_ret
            FROM fs
            WHERE next_ret IS NOT NULL
            ORDER BY date, factor
            """,
            [last_date, last_date],
        ).fetchall()

    if not rows:
        log.info("compute_factor_returns: no new data to process")
        return

    # Aggregate by date + factor
    from collections import defaultdict

    long_rets: dict[tuple[date, str], list[float]] = defaultdict(list)
    short_rets: dict[tuple[date, str], list[float]] = defaultdict(list)

    for row in rows:
        dt, factor, pct_univ, next_ret = row[0], row[1], row[2], row[3]
        if pct_univ is None or next_ret is None:
            continue
        key: tuple[date, str] = (dt, factor)
        if pct_univ >= 0.80:
            long_rets[key].append(float(next_ret))
        elif pct_univ <= 0.20:
            short_rets[key].append(float(next_ret))

    inserts: list[tuple[date, str, float, float, float]] = []
    for key in sorted(long_rets | short_rets):
        lr = long_rets.get(key, [])
        sr = short_rets.get(key, [])
        if not lr or not sr:
            continue
        long_ret = sum(lr) / len(lr)
        short_ret = sum(sr) / len(sr)
        inserts.append((key[0], key[1], long_ret, short_ret, long_ret - short_ret))

    if not inserts:
        log.info("compute_factor_returns: no complete long-short pairs found")
        return

    with duck.cursor() as cur:
        cur.executemany(
            "INSERT OR REPLACE INTO factor_return (date, factor, long_ret, short_ret, ls_ret) "
            "VALUES (?, ?, ?, ?, ?)",
            inserts,
        )
    log.info("compute_factor_returns: stored %d factor-date pairs", len(inserts))


def latest_factor_returns(duck: DuckDB, lookback_days: int = 252) -> list[FactorReturnSeries]:
    """Return L/S return series for each factor over the last `lookback_days` days."""
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT date, factor, long_ret, short_ret, ls_ret FROM factor_return "
            "WHERE date >= CURRENT_DATE - ? ORDER BY factor, date",
            [lookback_days],
        ).fetchall()

    series: dict[
        str,
        tuple[list[date], list[float | None], list[float | None], list[float | None]],
    ] = {}
    for row in rows:
        f = row[1]
        if f not in series:
            series[f] = ([], [], [], [])
        series[f][0].append(row[0])
        series[f][1].append(float(row[4]) if row[4] is not None else None)
        series[f][2].append(float(row[2]) if row[2] is not None else None)
        series[f][3].append(float(row[3]) if row[3] is not None else None)

    return [
        FactorReturnSeries(
            factor=f,
            dates=series[f][0],
            ls_returns=series[f][1],
            long_returns=series[f][2],
            short_returns=series[f][3],
        )
        for f in sorted(series)
    ]
