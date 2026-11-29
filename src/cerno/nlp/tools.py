# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copilot tools — thin wrappers over internal APIs (M8 §3)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from cerno.storage import Storage


@dataclass
class CopilotContext:
    storage: Storage
    # Optional: router and quotes layer injected if available
    providers: Any | None = None  # ProviderLayer
    quotes: Any | None = None  # QuoteService


# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------

TOOLS: dict[str, dict[str, Any]] = {
    "get_quote": {
        "description": "Fetch the latest quote (price, change, volume) for a ticker symbol.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Ticker symbol, e.g. NVDA"},
            },
            "required": ["symbol"],
        },
    },
    "get_fundamentals": {
        "description": (
            "Fetch key income-statement and balance-sheet metrics for a ticker. "
            "Returns the most recent annual figures."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Ticker symbol"},
            },
            "required": ["symbol"],
        },
    },
    "get_factor_scores": {
        "description": (
            "Return Cerno factor scores (quality, value, momentum, growth, revision, "
            "sentiment, cerno_score) for a ticker with cross-sectional percentiles."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Ticker symbol"},
            },
            "required": ["symbol"],
        },
    },
    "search_news": {
        "description": "Search recent news headlines and summaries for a ticker or topic.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "Ticker symbol (optional if query is set)",
                },
                "query": {
                    "type": "string",
                    "description": "Full-text search query (optional)",
                },
                "limit": {
                    "type": "integer",
                    "default": 5,
                    "description": "Max number of results (1-10)",
                },
            },
            "required": [],
        },
    },
    "get_graph_neighbors": {
        "description": (
            "Return supply-chain / relationship graph neighbors for a company: "
            "customers, suppliers, competitors, and partners up to depth 1."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Ticker symbol or entity name"},
                "direction": {
                    "type": "string",
                    "enum": ["both", "upstream", "downstream"],
                    "default": "both",
                },
            },
            "required": ["symbol"],
        },
    },
    "run_screen": {
        "description": (
            "Run a screener query and return the top matching stocks. "
            "Use natural-language filter expressions like "
            "'cerno_score > 70 AND sector = Technology'."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Screener filter string",
                },
                "limit": {
                    "type": "integer",
                    "default": 10,
                    "description": "Number of results (1-20)",
                },
            },
            "required": ["query"],
        },
    },
}

TOOLS_JSON = str(
    [
        {"name": name, **spec}
        for name, spec in TOOLS.items()
    ]
)


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------


async def execute_tool(
    name: str, args: dict[str, Any], ctx: CopilotContext
) -> dict[str, Any]:
    """Dispatch a tool call and return a JSON-serialisable result."""
    duck = ctx.storage.duck

    if name == "get_quote":
        return await _get_quote(args["symbol"], ctx)

    if name == "get_fundamentals":
        return await _get_fundamentals(args["symbol"], duck)

    if name == "get_factor_scores":
        return await _get_factor_scores(args["symbol"], duck)

    if name == "search_news":
        return await _search_news(
            args.get("symbol", ""),
            args.get("query", ""),
            int(args.get("limit", 5)),
            duck,
        )

    if name == "get_graph_neighbors":
        return await _get_graph_neighbors(
            args["symbol"],
            args.get("direction", "both"),
            duck,
        )

    if name == "run_screen":
        return await _run_screen(
            args["query"],
            int(args.get("limit", 10)),
            duck,
        )

    raise ValueError(f"Unknown tool: {name!r}")


async def _get_quote(symbol: str, ctx: CopilotContext) -> dict[str, Any]:
    sym = symbol.strip().upper()
    if ctx.quotes is not None:
        await ctx.quotes.snapshot([sym])
        state = ctx.quotes.cache.get(sym)
        if state and state.last is not None:
            return {
                "symbol": sym,
                "last": state.last,
                "change_pct": state.change_pct,
                "volume": state.volume,
                "ts": state.ts.isoformat() if state.ts else None,
            }
    # Fallback: last bar from DuckDB
    with ctx.storage.duck.cursor() as cur:
        row = cur.execute(
            """SELECT s.ticker, b.c, b.date
               FROM bar_1d b
               JOIN security s ON s.id = b.security_id
               WHERE s.ticker = ?
               ORDER BY b.date DESC LIMIT 1""",
            [sym],
        ).fetchone()
    if row is None:
        return {"symbol": sym, "error": "no price data"}
    return {"symbol": row[0], "last": float(row[1]), "date": str(row[2])}


async def _get_fundamentals(symbol: str, duck: Any) -> dict[str, Any]:
    sym = symbol.strip().upper()
    with duck.cursor() as cur:
        # Key income statement items (revenue, net income, eps)
        rows = cur.execute(
            """SELECT fs.metric, fs.value, fs.unit, fs.period_end, fs.filed_at
               FROM fundamental_fact fs
               JOIN issuer i ON i.id = fs.issuer_id
               JOIN security s ON s.issuer_id = i.id
               WHERE s.ticker = ?
                 AND fs.metric IN (
                   'Revenue', 'NetIncome', 'EPS', 'GrossProfit',
                   'OperatingIncome', 'TotalAssets', 'TotalDebt',
                   'CashAndEquivalents', 'FreeCashFlow', 'DividendPerShare'
                 )
               ORDER BY fs.period_end DESC, fs.filed_at DESC
               LIMIT 30""",
            [sym],
        ).fetchall()
    if not rows:
        return {"symbol": sym, "error": "no fundamentals data"}
    # Keep latest value per metric
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for metric, value, unit, period_end, filed_at in rows:
        if metric not in seen:
            seen.add(metric)
            items.append(
                {
                    "metric": metric,
                    "value": float(value) if value is not None else None,
                    "unit": unit,
                    "period_end": str(period_end),
                    "filed_at": str(filed_at),
                }
            )
    return {"symbol": sym, "fundamentals": items}


async def _get_factor_scores(symbol: str, duck: Any) -> dict[str, Any]:
    from cerno.quant.factors import latest_scores

    sym = symbol.strip().upper()
    with duck.cursor() as cur:
        row = cur.execute(
            "SELECT i.id FROM issuer i "
            "JOIN security s ON s.issuer_id = i.id "
            "WHERE s.ticker = ? LIMIT 1",
            [sym],
        ).fetchone()
    if row is None:
        return {"symbol": sym, "error": "ticker not found"}

    issuer_id = str(row[0])
    as_of, scores = await asyncio.to_thread(latest_scores, duck, issuer_id)
    if not scores:
        return {"symbol": sym, "error": "no factor scores"}

    return {
        "symbol": sym,
        "as_of": str(as_of),
        "factors": [
            {
                "factor": s.factor,
                "z": round(s.z, 3) if s.z is not None else None,
                "pct_universe": round(s.pct_universe, 1) if s.pct_universe is not None else None,
            }
            for s in scores
        ],
    }


async def _search_news(
    symbol: str, query: str, limit: int, duck: Any
) -> dict[str, Any]:
    limit = max(1, min(10, limit))
    sym = symbol.strip().upper()
    with duck.cursor() as cur:
        if sym:
            rows = cur.execute(
                """SELECT d.id, d.title, d.summary, d.published_at, d.url, d.provider
                   FROM document d
                   JOIN doc_symbol ds ON ds.doc_id = d.id
                   WHERE ds.symbol = ?
                   ORDER BY d.published_at DESC
                   LIMIT ?""",
                [sym, limit],
            ).fetchall()
        elif query:
            rows = cur.execute(
                """SELECT id, title, summary, published_at, url, provider
                   FROM document
                   WHERE title ILIKE ? OR summary ILIKE ?
                   ORDER BY published_at DESC
                   LIMIT ?""",
                [f"%{query}%", f"%{query}%", limit],
            ).fetchall()
        else:
            rows = cur.execute(
                """SELECT id, title, summary, published_at, url, provider
                   FROM document
                   ORDER BY published_at DESC
                   LIMIT ?""",
                [limit],
            ).fetchall()
    items = [
        {
            "id": str(row[0]),
            "title": row[1],
            "summary": row[2],
            "published_at": str(row[3]),
            "url": row[4],
            "provider": row[5],
        }
        for row in rows
    ]
    return {"symbol": sym or None, "query": query or None, "items": items}


async def _get_graph_neighbors(
    symbol: str, direction: str, duck: Any
) -> dict[str, Any]:
    from cerno.graph.store import get_ego_graph

    result = await asyncio.to_thread(get_ego_graph, duck, symbol, None, direction)
    if result is None:
        return {"symbol": symbol, "error": "entity not found"}

    neighbors = [
        {
            "id": n.id,
            "name": n.name,
            "ticker": n.ticker,
            "kind": n.kind,
        }
        for n in result.nodes
        if n.id != result.center.id
    ]
    edges = [
        {
            "source": e.src,
            "target": e.dst,
            "type": e.type,
            "confidence": round(e.confidence, 2),
        }
        for e in result.edges
    ]
    return {
        "symbol": symbol,
        "center": result.center.name,
        "neighbors": neighbors[:20],
        "edges": edges[:20],
    }


async def _run_screen(query: str, limit: int, duck: Any) -> dict[str, Any]:
    from cerno.quant.screener import parse_query, run_screen

    limit = max(1, min(20, limit))
    chips = await asyncio.to_thread(parse_query, query)
    rows, total = await asyncio.to_thread(run_screen, duck, chips, limit=limit)
    return {
        "query": query,
        "total_matching": total,
        "results": [
            {
                "ticker": r.ticker,
                "name": r.name,
                "sector": r.sector,
                "cerno_score": r.cerno_score,
                "market_cap_b": round(r.mkt_cap / 1e9, 2) if r.mkt_cap else None,
            }
            for r in rows
        ],
    }
