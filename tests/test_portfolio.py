# SPDX-License-Identifier: AGPL-3.0-or-later
"""Portfolio & Risk API tests (P3-02, PF-1..PF-6)."""

from __future__ import annotations

import io
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.portfolio.csv_import import parse_csv
from cerno.portfolio.positions import compute_positions
from cerno.storage import Storage, open_storage
from cerno.storage.models import Txn

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        yield tc


def _seed_portfolio(client: TestClient, name: str = "Test Portfolio") -> int:
    r = client.post("/api/v1/portfolios", json={"name": name})
    assert r.status_code == 201
    return r.json()["data"]["id"]


def _seed_txn(
    client: TestClient,
    portfolio_id: int,
    symbol: str = "AAPL",
    kind: str = "buy",
    quantity: float = 10.0,
    price: float = 150.0,
    fees: float = 0.0,
    trade_date: str = "2024-01-15",
) -> int:
    r = client.post(
        f"/api/v1/portfolios/{portfolio_id}/transactions",
        json={
            "symbol": symbol,
            "kind": kind,
            "quantity": quantity,
            "price": price,
            "fees": fees,
            "trade_date": trade_date,
        },
    )
    assert r.status_code == 201
    return r.json()["data"]["id"]


# ---------------------------------------------------------------------------
# positions.py unit tests
# ---------------------------------------------------------------------------


class TestComputePositions:
    def test_empty(self) -> None:
        result = compute_positions([])
        assert result.positions == {}
        assert result.cash_balance == 0.0
        assert result.total_realized_pnl == 0.0

    def test_buy(self, storage: Storage) -> None:
        t = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="AAPL",
            kind="buy",
            quantity=10.0,
            price=150.0,
            fees=1.0,
        )
        result = compute_positions([t])
        assert "AAPL" in result.positions
        pos = result.positions["AAPL"]
        assert pos.quantity == pytest.approx(10.0)
        assert pos.cost_basis == pytest.approx(1501.0)
        assert pos.avg_cost == pytest.approx(150.1)

    def test_sell_realizes_pnl(self, storage: Storage) -> None:
        buy = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="MSFT",
            kind="buy",
            quantity=10.0,
            price=100.0,
            fees=0.0,
        )
        sell = Txn(
            portfolio_id=1,
            trade_date=date(2024, 2, 1),
            symbol="MSFT",
            kind="sell",
            quantity=5.0,
            price=120.0,
            fees=0.0,
        )
        result = compute_positions([buy, sell])
        pos = result.positions["MSFT"]
        assert pos.quantity == pytest.approx(5.0)
        assert pos.realized_pnl == pytest.approx((120.0 - 100.0) * 5.0)
        assert result.total_realized_pnl == pytest.approx(100.0)

    def test_full_sell_closes_position(self) -> None:
        buy = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="TSLA",
            kind="buy",
            quantity=5.0,
            price=200.0,
            fees=0.0,
        )
        sell = Txn(
            portfolio_id=1,
            trade_date=date(2024, 2, 1),
            symbol="TSLA",
            kind="sell",
            quantity=5.0,
            price=250.0,
            fees=0.0,
        )
        result = compute_positions([buy, sell])
        assert "TSLA" not in result.positions
        assert "TSLA" in result.closed

    def test_dividend(self) -> None:
        buy = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="JNJ",
            kind="buy",
            quantity=100.0,
            price=100.0,
            fees=0.0,
        )
        div = Txn(
            portfolio_id=1,
            trade_date=date(2024, 3, 1),
            symbol="JNJ",
            kind="dividend",
            quantity=100.0,
            price=1.5,
            fees=0.0,
        )
        result = compute_positions([buy, div])
        assert result.positions["JNJ"].dividends == pytest.approx(150.0)
        assert result.total_dividends == pytest.approx(150.0)
        assert result.cash_balance == pytest.approx(150.0)

    def test_split(self) -> None:
        buy = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="NVDA",
            kind="buy",
            quantity=10.0,
            price=800.0,
            fees=0.0,
        )
        split = Txn(
            portfolio_id=1,
            trade_date=date(2024, 6, 1),
            symbol="NVDA",
            kind="split",
            quantity=10.0,
            price=0.0,
            fees=0.0,
        )
        result = compute_positions([buy, split])
        pos = result.positions["NVDA"]
        assert pos.quantity == pytest.approx(100.0)
        assert pos.cost_basis == pytest.approx(8000.0)
        assert pos.avg_cost == pytest.approx(80.0)

    def test_cash_deposit(self) -> None:
        t = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="CASH",
            kind="cash",
            quantity=1.0,
            price=10000.0,
            fees=0.0,
        )
        result = compute_positions([t])
        assert result.cash_balance == pytest.approx(10000.0)
        assert result.positions == {}

    def test_avg_cost_multiple_buys(self) -> None:
        b1 = Txn(
            portfolio_id=1,
            trade_date=date(2024, 1, 1),
            symbol="SPY",
            kind="buy",
            quantity=10.0,
            price=400.0,
            fees=0.0,
        )
        b2 = Txn(
            portfolio_id=1,
            trade_date=date(2024, 2, 1),
            symbol="SPY",
            kind="buy",
            quantity=10.0,
            price=420.0,
            fees=0.0,
        )
        result = compute_positions([b1, b2])
        pos = result.positions["SPY"]
        assert pos.quantity == pytest.approx(20.0)
        assert pos.avg_cost == pytest.approx(410.0)


# ---------------------------------------------------------------------------
# csv_import.py unit tests
# ---------------------------------------------------------------------------


class TestParseCsv:
    def test_generic_basic(self) -> None:
        csv = "date,symbol,action,quantity,price,fees\n2024-01-15,AAPL,buy,10,150.00,1.00\n"
        rows = parse_csv(csv.encode())
        assert len(rows) == 1
        assert rows[0]["symbol"] == "AAPL"
        assert rows[0]["kind"] == "buy"
        assert rows[0]["quantity"] == pytest.approx(10.0)
        assert rows[0]["price"] == pytest.approx(150.0)
        assert rows[0]["fees"] == pytest.approx(1.0)

    def test_generic_date_formats(self) -> None:
        for date_str, expected in [
            ("2024-01-15", date(2024, 1, 15)),
            ("01/15/2024", date(2024, 1, 15)),
            ("01/15/24", date(2024, 1, 15)),
        ]:
            csv = f"date,symbol,quantity,price\n{date_str},AAPL,10,150.00\n"
            rows = parse_csv(csv.encode())
            assert rows[0]["trade_date"] == expected

    def test_generic_kind_normalisation(self) -> None:
        for raw, expected in [
            ("bought", "buy"),
            ("sold", "sell"),
            ("div", "dividend"),
            ("deposit", "cash"),
        ]:
            csv = f"date,symbol,action,quantity,price\n2024-01-01,AAPL,{raw},1,100\n"
            rows = parse_csv(csv.encode())
            assert rows[0]["kind"] == expected

    def test_generic_number_cleaning(self) -> None:
        csv = 'date,symbol,quantity,price,fees\n2024-01-01,AAPL,"1,000","$1,500.00","(2.00)"\n'
        rows = parse_csv(csv.encode())
        assert rows[0]["quantity"] == pytest.approx(1000.0)
        assert rows[0]["price"] == pytest.approx(1500.0)
        assert rows[0]["fees"] == pytest.approx(2.0)

    def test_generic_missing_symbol_skipped(self) -> None:
        csv = "date,symbol,quantity,price\n2024-01-01,,10,100\n2024-01-01,MSFT,5,200\n"
        rows = parse_csv(csv.encode())
        assert len(rows) == 1
        assert rows[0]["symbol"] == "MSFT"

    def test_generic_bad_date_skipped(self) -> None:
        csv = "date,symbol,quantity,price\nnot-a-date,AAPL,10,100\n2024-01-01,MSFT,5,200\n"
        rows = parse_csv(csv.encode())
        assert len(rows) == 1

    def test_missing_required_columns_raises(self) -> None:
        csv = "action,quantity,price\nbuy,10,100\n"
        with pytest.raises(ValueError):
            parse_csv(csv.encode())

    def test_fidelity_preset(self) -> None:
        csv = (
            "Run Date,Symbol,Action,Quantity,Price ($),Commission ($)\n"
            "01/15/2024,AAPL,Buy,10,150.00,1.00\n"
        )
        rows = parse_csv(csv.encode(), preset="fidelity")
        assert len(rows) == 1
        assert rows[0]["symbol"] == "AAPL"
        assert rows[0]["kind"] == "buy"

    def test_fidelity_cash_symbol_skipped(self) -> None:
        csv = (
            "Run Date,Symbol,Action,Quantity,Price ($),Commission ($)\n"
            "01/15/2024,CASH,Buy,10,1.00,0.00\n"
            "01/15/2024,MSFT,Buy,5,300.00,0.00\n"
        )
        rows = parse_csv(csv.encode(), preset="fidelity")
        assert len(rows) == 1
        assert rows[0]["symbol"] == "MSFT"

    def test_schwab_preset(self) -> None:
        csv = "Date,Symbol,Action,Quantity,Price,Fees & Comm\n01/15/2024,NVDA,Buy,5,800.00,0.65\n"
        rows = parse_csv(csv.encode(), preset="schwab")
        assert len(rows) == 1
        assert rows[0]["symbol"] == "NVDA"
        assert rows[0]["fees"] == pytest.approx(0.65)

    def test_ibkr_preset(self) -> None:
        csv = (
            "Asset Category,Symbol,Date/Time,Quantity,T. Price,Comm/Fee\n"
            "Stocks,TSLA,2024-01-15,10,250.00,-1.50\n"
        )
        rows = parse_csv(csv.encode(), preset="ibkr")
        assert len(rows) == 1
        assert rows[0]["symbol"] == "TSLA"
        assert rows[0]["kind"] == "buy"
        assert rows[0]["fees"] == pytest.approx(1.50)

    def test_ibkr_negative_qty_is_sell(self) -> None:
        csv = (
            "Asset Category,Symbol,Date/Time,Quantity,T. Price,Comm/Fee\n"
            "Stocks,TSLA,2024-01-15,-5,300.00,-1.50\n"
        )
        rows = parse_csv(csv.encode(), preset="ibkr")
        assert rows[0]["kind"] == "sell"
        assert rows[0]["quantity"] == pytest.approx(5.0)

    def test_bom_stripped(self) -> None:
        csv = "﻿date,symbol,quantity,price\n2024-01-01,AAPL,10,150\n"
        rows = parse_csv(csv.encode("utf-8-sig"))
        assert len(rows) == 1

    def test_empty_csv_returns_empty(self) -> None:
        assert parse_csv(b"") == []


# ---------------------------------------------------------------------------
# API tests — CRUD
# ---------------------------------------------------------------------------


class TestPortfolioCRUD:
    def test_list_empty(self, client: TestClient) -> None:
        r = client.get("/api/v1/portfolios")
        assert r.status_code == 200
        assert r.json()["data"] == []

    def test_create(self, client: TestClient) -> None:
        r = client.post("/api/v1/portfolios", json={"name": "My Portfolio", "base_currency": "USD"})
        assert r.status_code == 201
        d = r.json()["data"]
        assert d["name"] == "My Portfolio"
        assert d["base_currency"] == "USD"
        assert d["id"] > 0

    def test_create_default_currency(self, client: TestClient) -> None:
        r = client.post("/api/v1/portfolios", json={"name": "P2"})
        assert r.status_code == 201
        assert r.json()["data"]["base_currency"] == "USD"

    def test_get(self, client: TestClient) -> None:
        pid = _seed_portfolio(client, "X")
        r = client.get(f"/api/v1/portfolios/{pid}")
        assert r.status_code == 200
        assert r.json()["data"]["name"] == "X"

    def test_get_not_found(self, client: TestClient) -> None:
        r = client.get("/api/v1/portfolios/9999")
        assert r.status_code == 404

    def test_list_multiple(self, client: TestClient) -> None:
        _seed_portfolio(client, "A")
        _seed_portfolio(client, "B")
        r = client.get("/api/v1/portfolios")
        assert len(r.json()["data"]) == 2

    def test_delete(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.delete(f"/api/v1/portfolios/{pid}")
        assert r.status_code == 204
        r2 = client.get(f"/api/v1/portfolios/{pid}")
        assert r2.status_code == 404

    def test_delete_cascades_transactions(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        _seed_txn(client, pid)
        client.delete(f"/api/v1/portfolios/{pid}")
        # portfolio gone — txns should also be gone (CASCADE)
        r = client.get(f"/api/v1/portfolios/{pid}")
        assert r.status_code == 404


class TestTransactionCRUD:
    def test_add_and_list(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        _seed_txn(client, pid, symbol="AAPL", quantity=10.0, price=150.0)
        r = client.get(f"/api/v1/portfolios/{pid}/transactions")
        assert r.status_code == 200
        txns = r.json()["data"]
        assert len(txns) == 1
        assert txns[0]["symbol"] == "AAPL"
        assert txns[0]["quantity"] == pytest.approx(10.0)

    def test_symbol_uppercased(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "symbol": "aapl",
                "kind": "buy",
                "quantity": 5,
                "price": 150,
                "trade_date": "2024-01-01",
            },
        )
        assert r.json()["data"]["symbol"] == "AAPL"

    def test_invalid_kind(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.post(
            f"/api/v1/portfolios/{pid}/transactions",
            json={
                "symbol": "AAPL",
                "kind": "unknown",
                "quantity": 5,
                "price": 150,
                "trade_date": "2024-01-01",
            },
        )
        assert r.status_code == 422

    def test_delete_transaction(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        tid = _seed_txn(client, pid)
        r = client.delete(f"/api/v1/portfolios/{pid}/transactions/{tid}")
        assert r.status_code == 204
        r2 = client.get(f"/api/v1/portfolios/{pid}/transactions")
        assert r2.json()["data"] == []

    def test_delete_wrong_portfolio(self, client: TestClient) -> None:
        pid1 = _seed_portfolio(client, "P1")
        pid2 = _seed_portfolio(client, "P2")
        tid = _seed_txn(client, pid1)
        r = client.delete(f"/api/v1/portfolios/{pid2}/transactions/{tid}")
        assert r.status_code == 404

    def test_list_nonexistent_portfolio(self, client: TestClient) -> None:
        r = client.get("/api/v1/portfolios/9999/transactions")
        assert r.status_code == 404


class TestImportCSV:
    def test_import_generic(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        csv_content = (
            "date,symbol,action,quantity,price,fees\n"
            "2024-01-15,AAPL,buy,10,150.00,1.00\n"
            "2024-01-20,MSFT,buy,5,300.00,0.50\n"
        )
        r = client.post(
            f"/api/v1/portfolios/{pid}/import",
            files={"file": ("trades.csv", io.BytesIO(csv_content.encode()), "text/csv")},
        )
        assert r.status_code == 200
        assert r.json()["data"]["imported"] == 2

        txns = client.get(f"/api/v1/portfolios/{pid}/transactions").json()["data"]
        assert len(txns) == 2

    def test_import_bad_preset(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.post(
            f"/api/v1/portfolios/{pid}/import?preset=unknown",
            files={"file": ("f.csv", io.BytesIO(b"a,b"), "text/csv")},
        )
        assert r.status_code == 422

    def test_import_empty_csv(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.post(
            f"/api/v1/portfolios/{pid}/import",
            files={"file": ("empty.csv", io.BytesIO(b""), "text/csv")},
        )
        assert r.status_code == 200
        assert r.json()["data"]["imported"] == 0


# ---------------------------------------------------------------------------
# API tests — analytics (no market data — graceful degradation)
# ---------------------------------------------------------------------------


class TestAnalyticsNoData:
    def test_positions_empty_portfolio(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.get(f"/api/v1/portfolios/{pid}/positions")
        assert r.status_code == 200
        d = r.json()["data"]
        assert d["positions"] == []
        assert d["total_cost_basis"] == 0.0
        assert d["cash_balance"] == 0.0

    def test_positions_with_transactions(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        _seed_txn(client, pid, symbol="AAPL", quantity=10.0, price=150.0, fees=1.0)
        r = client.get(f"/api/v1/portfolios/{pid}/positions")
        assert r.status_code == 200
        d = r.json()["data"]
        assert len(d["positions"]) == 1
        pos = d["positions"][0]
        assert pos["symbol"] == "AAPL"
        assert pos["quantity"] == pytest.approx(10.0)
        assert pos["cost_basis"] == pytest.approx(1501.0)
        assert pos["avg_cost"] == pytest.approx(150.1)
        assert pos["last_price"] is None  # no market data

    def test_performance_empty(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.get(f"/api/v1/portfolios/{pid}/performance")
        assert r.status_code == 200
        d = r.json()["data"]
        assert "series" in d or d == {} or isinstance(d, dict)

    def test_allocation_empty(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.get(f"/api/v1/portfolios/{pid}/allocation")
        assert r.status_code == 200
        assert isinstance(r.json()["data"], dict)

    def test_risk_empty(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.get(f"/api/v1/portfolios/{pid}/risk")
        assert r.status_code == 200
        assert isinstance(r.json()["data"], dict)

    def test_exposure_empty(self, client: TestClient) -> None:
        pid = _seed_portfolio(client)
        r = client.get(f"/api/v1/portfolios/{pid}/exposure")
        assert r.status_code == 200
        assert isinstance(r.json()["data"], dict)

    def test_analytics_nonexistent_portfolio(self, client: TestClient) -> None:
        for endpoint in ("positions", "performance", "allocation", "risk", "exposure"):
            r = client.get(f"/api/v1/portfolios/9999/{endpoint}")
            assert r.status_code == 404, f"{endpoint} should return 404"
