# SPDX-License-Identifier: AGPL-3.0-or-later
"""Portfolio & Risk API (P3-02, PF-1..PF-6)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.portfolio.analytics import (
    compute_allocation,
    compute_factor_exposure,
    compute_performance,
    compute_risk,
)
from cerno.portfolio.csv_import import PRESETS, parse_csv
from cerno.portfolio.positions import compute_positions
from cerno.storage import Storage
from cerno.storage.models import Portfolio, Txn

router = APIRouter(prefix="/api/v1/portfolios", tags=["portfolio"])

_TXN_KINDS = frozenset({"buy", "sell", "dividend", "split", "cash"})


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------


class PortfolioIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    base_currency: str = Field(default="USD", min_length=3, max_length=3)


class PortfolioOut(BaseModel):
    id: int
    name: str
    base_currency: str
    created_at: datetime


class TxnIn(BaseModel):
    trade_date: date
    symbol: str = Field(min_length=1, max_length=32)
    kind: str
    quantity: float = Field(gt=0)
    price: float = Field(ge=0)
    fees: float = Field(default=0.0, ge=0)

    model_config = {"str_strip_whitespace": True}


class TxnOut(BaseModel):
    id: int
    trade_date: date
    symbol: str
    kind: str
    quantity: float
    price: float
    fees: float


class PositionOut(BaseModel):
    symbol: str
    quantity: float
    avg_cost: float
    cost_basis: float
    realized_pnl: float
    dividends: float
    last_price: float | None = None
    market_value: float | None = None
    unrealized_pnl: float | None = None
    unrealized_pnl_pct: float | None = None


class PositionsOut(BaseModel):
    positions: list[PositionOut]
    total_cost_basis: float
    total_market_value: float | None = None
    total_unrealized_pnl: float | None = None
    total_realized_pnl: float
    total_dividends: float
    cash_balance: float


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _storage(request: Request) -> Storage:
    return request.app.state.storage  # type: ignore[no-any-return]


def _get_portfolio(storage: Storage, portfolio_id: int) -> Portfolio:
    with storage.sessions() as s:
        pf = s.get(Portfolio, portfolio_id)
    if pf is None:
        raise HTTPException(404, f"Portfolio {portfolio_id} not found")
    return pf


def _get_txns(storage: Storage, portfolio_id: int) -> list[Txn]:
    with storage.sessions() as s:
        return list(
            s.query(Txn).filter_by(portfolio_id=portfolio_id).order_by(Txn.trade_date).all()
        )


def _enrich_positions(
    positions: dict[str, Any],
    duck: Any,
) -> list[PositionOut]:
    """Enrich open positions with current prices from screen_row."""
    if not positions:
        return []
    tickers = list(positions.keys())
    placeholders = ",".join("?" * len(tickers))
    prices: dict[str, float] = {}
    try:
        with duck.cursor() as cur:
            cur.execute(
                "SELECT ticker, price"  # noqa: S608
                f" FROM screen_row WHERE ticker IN ({placeholders})",
                tickers,
            )
            prices = {r[0]: float(r[1]) for r in cur.fetchall() if r[1] is not None}
    except Exception:  # noqa: S110
        pass

    out: list[PositionOut] = []
    for ticker, pos in positions.items():
        last_price = prices.get(ticker)
        mv = pos.quantity * last_price if last_price else None
        upnl = (mv - pos.cost_basis) if mv is not None else None
        upnl_pct = (upnl / pos.cost_basis) if (upnl is not None and pos.cost_basis > 0) else None
        out.append(
            PositionOut(
                symbol=ticker,
                quantity=pos.quantity,
                avg_cost=round(pos.avg_cost, 4),
                cost_basis=round(pos.cost_basis, 2),
                realized_pnl=round(pos.realized_pnl, 2),
                dividends=round(pos.dividends, 2),
                last_price=round(last_price, 4) if last_price else None,
                market_value=round(mv, 2) if mv is not None else None,
                unrealized_pnl=round(upnl, 2) if upnl is not None else None,
                unrealized_pnl_pct=round(upnl_pct, 6) if upnl_pct is not None else None,
            )
        )
    return sorted(out, key=lambda p: p.market_value or 0, reverse=True)


def _txn_date(t: Txn) -> date:
    td = t.trade_date
    if hasattr(td, "date"):
        return td.date()
    return td


# ---------------------------------------------------------------------------
# Portfolio CRUD
# ---------------------------------------------------------------------------


@router.get("", operation_id="listPortfolios")
def list_portfolios(request: Request) -> Envelope[list[PortfolioOut]]:
    storage = _storage(request)
    with storage.sessions() as sess:
        pfs = sess.query(Portfolio).order_by(Portfolio.created_at).all()
        result = [
            PortfolioOut(
                id=p.id, name=p.name, base_currency=p.base_currency, created_at=p.created_at
            )
            for p in pfs
        ]
    return Envelope(data=result, meta=Meta())


@router.post("", status_code=201, operation_id="createPortfolio")
def create_portfolio(request: Request, body: PortfolioIn) -> Envelope[PortfolioOut]:
    storage = _storage(request)
    pf = Portfolio(name=body.name, base_currency=body.base_currency.upper())
    with storage.sessions() as sess:
        sess.add(pf)
        sess.commit()
        sess.refresh(pf)
    return Envelope(
        data=PortfolioOut(
            id=pf.id, name=pf.name, base_currency=pf.base_currency, created_at=pf.created_at
        ),
        meta=Meta(),
    )


@router.get("/{portfolio_id}", operation_id="getPortfolio")
def get_portfolio_route(request: Request, portfolio_id: int) -> Envelope[PortfolioOut]:
    pf = _get_portfolio(_storage(request), portfolio_id)
    return Envelope(
        data=PortfolioOut(
            id=pf.id, name=pf.name, base_currency=pf.base_currency, created_at=pf.created_at
        ),
        meta=Meta(),
    )


@router.delete("/{portfolio_id}", status_code=204, operation_id="deletePortfolio")
def delete_portfolio(request: Request, portfolio_id: int) -> None:
    storage = _storage(request)
    with storage.sessions() as sess:
        pf = sess.get(Portfolio, portfolio_id)
        if pf is None:
            raise HTTPException(404)
        sess.delete(pf)
        sess.commit()


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------


@router.get("/{portfolio_id}/transactions", operation_id="listTransactions")
def list_transactions(request: Request, portfolio_id: int) -> Envelope[list[TxnOut]]:
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txns = _get_txns(storage, portfolio_id)
    result = [
        TxnOut(
            id=t.id,
            trade_date=_txn_date(t),
            symbol=t.symbol,
            kind=t.kind,
            quantity=t.quantity,
            price=t.price,
            fees=t.fees,
        )
        for t in txns
    ]
    return Envelope(data=result, meta=Meta())


@router.post("/{portfolio_id}/transactions", status_code=201, operation_id="addTransaction")
def add_transaction(request: Request, portfolio_id: int, body: TxnIn) -> Envelope[TxnOut]:
    if body.kind not in _TXN_KINDS:
        raise HTTPException(422, f"kind must be one of {sorted(_TXN_KINDS)}")
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txn = Txn(
        portfolio_id=portfolio_id,
        trade_date=datetime.combine(body.trade_date, datetime.min.time()),
        symbol=body.symbol.upper(),
        kind=body.kind,
        quantity=body.quantity,
        price=body.price,
        fees=body.fees,
    )
    with storage.sessions() as sess:
        sess.add(txn)
        sess.commit()
        sess.refresh(txn)
    return Envelope(
        data=TxnOut(
            id=txn.id,
            trade_date=body.trade_date,
            symbol=txn.symbol,
            kind=txn.kind,
            quantity=txn.quantity,
            price=txn.price,
            fees=txn.fees,
        ),
        meta=Meta(),
    )


@router.delete(
    "/{portfolio_id}/transactions/{txn_id}", status_code=204, operation_id="deleteTransaction"
)
def delete_transaction(request: Request, portfolio_id: int, txn_id: int) -> None:
    storage = _storage(request)
    with storage.sessions() as sess:
        txn = sess.get(Txn, txn_id)
        if txn is None or txn.portfolio_id != portfolio_id:
            raise HTTPException(404)
        sess.delete(txn)
        sess.commit()


@router.post("/{portfolio_id}/import", operation_id="importPortfolioCSV")
async def import_csv(
    request: Request,
    portfolio_id: int,
    file: UploadFile = File(...),  # noqa: B008
    preset: str = Query(default="generic"),
) -> Envelope[dict[str, int]]:
    if preset not in PRESETS:
        raise HTTPException(422, f"preset must be one of {PRESETS}")
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    content = await file.read()
    try:
        parsed = parse_csv(content, preset)
    except Exception as exc:
        raise HTTPException(422, f"CSV parse error: {exc}") from exc
    if not parsed:
        return Envelope(data={"imported": 0}, meta=Meta())

    imported = 0
    with storage.sessions() as sess:
        for row in parsed:
            if row["kind"] not in _TXN_KINDS:
                continue
            sess.add(
                Txn(
                    portfolio_id=portfolio_id,
                    trade_date=datetime.combine(row["trade_date"], datetime.min.time()),
                    symbol=row["symbol"],
                    kind=row["kind"],
                    quantity=float(row["quantity"]),
                    price=float(row["price"]),
                    fees=float(row["fees"]),
                )
            )
            imported += 1
        sess.commit()
    return Envelope(data={"imported": imported}, meta=Meta())


# ---------------------------------------------------------------------------
# Analytics endpoints
# ---------------------------------------------------------------------------


@router.get("/{portfolio_id}/positions", operation_id="getPortfolioPositions")
def get_positions(request: Request, portfolio_id: int) -> Envelope[PositionsOut]:
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txns = _get_txns(storage, portfolio_id)
    ledger = compute_positions(txns)

    enriched = _enrich_positions(ledger.positions, storage.duck)
    total_mv: float | None = None
    total_upnl: float | None = None
    if enriched:
        mv_vals = [p.market_value for p in enriched if p.market_value is not None]
        upnl_vals = [p.unrealized_pnl for p in enriched if p.unrealized_pnl is not None]
        total_mv = round(sum(mv_vals), 2) if mv_vals else None
        total_upnl = round(sum(upnl_vals), 2) if upnl_vals else None

    return Envelope(
        data=PositionsOut(
            positions=enriched,
            total_cost_basis=round(sum(p.cost_basis for p in enriched), 2),
            total_market_value=total_mv,
            total_unrealized_pnl=total_upnl,
            total_realized_pnl=round(ledger.total_realized_pnl, 2),
            total_dividends=round(ledger.total_dividends, 2),
            cash_balance=round(ledger.cash_balance, 2),
        ),
        meta=Meta(),
    )


@router.get("/{portfolio_id}/performance", operation_id="getPortfolioPerformance")
async def get_performance(
    request: Request,
    portfolio_id: int,
    as_of: date | None = Query(default=None),  # noqa: B008
) -> Envelope[dict[str, Any]]:
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txns = _get_txns(storage, portfolio_id)
    ledger = compute_positions(txns)
    result = await asyncio.to_thread(compute_performance, txns, ledger, storage.duck, as_of)
    return Envelope(data=result, meta=Meta())


@router.get("/{portfolio_id}/allocation", operation_id="getPortfolioAllocation")
async def get_allocation(request: Request, portfolio_id: int) -> Envelope[dict[str, Any]]:
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txns = _get_txns(storage, portfolio_id)
    ledger = compute_positions(txns)
    result = await asyncio.to_thread(compute_allocation, ledger.positions, storage.duck)
    return Envelope(data=result, meta=Meta())


@router.get("/{portfolio_id}/risk", operation_id="getPortfolioRisk")
async def get_risk(
    request: Request,
    portfolio_id: int,
    as_of: date | None = Query(default=None),  # noqa: B008
) -> Envelope[dict[str, Any]]:
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txns = _get_txns(storage, portfolio_id)
    result = await asyncio.to_thread(compute_risk, txns, storage.duck, as_of)
    return Envelope(data=result, meta=Meta())


@router.get("/{portfolio_id}/exposure", operation_id="getPortfolioExposure")
async def get_exposure(request: Request, portfolio_id: int) -> Envelope[dict[str, Any]]:
    storage = _storage(request)
    _get_portfolio(storage, portfolio_id)
    txns = _get_txns(storage, portfolio_id)
    ledger = compute_positions(txns)
    result = await asyncio.to_thread(compute_factor_exposure, ledger.positions, storage.duck)
    return Envelope(data=result, meta=Meta())
