# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shock propagation engine (P3-03, RG-5).

Given a shock (e.g. TSM falls 10%), compute the implied impact on every connected
issuer based on precomputed path exposure, then compare to observed recent returns.
"""

from __future__ import annotations

from dataclasses import dataclass

from cerno.graph.traversal import ExposureRow, get_exposure_rows
from cerno.storage.duck import DuckDB


@dataclass
class ShockResult:
    node_id: str
    ticker: str | None
    name: str
    tier: int
    exposure: float  # path exposure (product of weights × confidences)
    implied_impact: float  # shock_pct × exposure
    actual_return: float | None  # observed recent return (None if no price data)
    priced_in: bool | None  # True if |actual_return| ≥ 50% of |implied_impact|


def simulate_shock(
    duck: DuckDB,
    source_ticker_or_id: str,
    shock_pct: float,
    lookback_days: int = 5,
) -> list[ShockResult]:
    """Propagate a price shock from source across the graph.

    Returns one row per exposed entity, sorted by |implied_impact| desc.
    """
    # Resolve source entity id
    q = source_ticker_or_id.upper()
    with duck.cursor() as cur:
        cur.execute(
            "SELECT id FROM graph_entity WHERE upper(ticker) = ? OR id = ?",
            [q, source_ticker_or_id],
        )
        row = cur.fetchone()
    if row is None:
        return []
    center_id: str = row[0]

    # Get exposure rows
    exposure_rows = get_exposure_rows(duck, center_id)
    if not exposure_rows:
        return []

    # Load entity metadata for all exposed nodes
    node_ids = [r.node_id for r in exposure_rows]
    placeholders = ",".join("?" * len(node_ids))
    with duck.cursor() as cur:
        cur.execute(
            f"SELECT id, name, ticker FROM graph_entity WHERE id IN ({placeholders})",  # noqa: S608
            node_ids,
        )
        entity_map: dict[str, tuple[str, str | None]] = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

    # Load recent returns from bar_1d if available
    tickers_with_data: set[str] = set()
    recent_returns: dict[str, float] = {}
    ticker_to_node: dict[str, str] = {}
    for nid, (_, ticker) in entity_map.items():
        if ticker:
            ticker_to_node[ticker] = nid

    if ticker_to_node:
        t_placeholders = ",".join("?" * len(ticker_to_node))
        with duck.cursor() as cur:
            cur.execute(
                f"""
                WITH ranked AS (
                    SELECT
                        b.ticker,
                        b.close,
                        ROW_NUMBER() OVER (PARTITION BY b.ticker ORDER BY b.date DESC) AS rn
                    FROM bar_1d b
                    WHERE b.ticker IN ({t_placeholders})
                ),
                latest  AS (SELECT ticker, close FROM ranked WHERE rn = 1),
                earlier AS (SELECT ticker, close FROM ranked WHERE rn = ?)
                SELECT l.ticker,
                       (l.close - e.close) / NULLIF(e.close, 0) AS ret
                FROM latest l
                JOIN earlier e USING (ticker)
                """,  # noqa: S608
                [*ticker_to_node.keys(), lookback_days + 1],
            )
            for ticker, ret in cur.fetchall():
                if ret is not None:
                    recent_returns[ticker] = float(ret)
                    tickers_with_data.add(ticker)

    results: list[ShockResult] = []
    exposure_map: dict[str, ExposureRow] = {r.node_id: r for r in exposure_rows}

    for node_id, (name, ticker) in entity_map.items():
        er = exposure_map.get(node_id)
        if er is None:
            continue
        implied = shock_pct * er.exposure
        actual = recent_returns.get(ticker) if ticker else None
        priced_in: bool | None = None
        if actual is not None and implied != 0:
            priced_in = abs(actual) >= 0.5 * abs(implied)
        results.append(
            ShockResult(
                node_id=node_id,
                ticker=ticker,
                name=name,
                tier=er.tier,
                exposure=er.exposure,
                implied_impact=implied,
                actual_return=actual,
                priced_in=priced_in,
            )
        )

    results.sort(key=lambda r: abs(r.implied_impact), reverse=True)
    return results
