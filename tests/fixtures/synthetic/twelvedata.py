# SPDX-License-Identifier: AGPL-3.0-or-later

"""Synthetic Twelve Data fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/twelvedata.py`
Reference: https://twelvedata.com/docs
The `apikey` parameter is never stored in cassettes (the contract kit scrubs it).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cassette import interaction, write_cassette

API = "https://api.twelvedata.com"
P = "twelvedata"


def bar(dt: str, c: float) -> dict[str, object]:
    return {"datetime": dt, "open": str(round(c - 0.5, 4)), "high": str(round(c + 1.0, 4)),
            "low": str(round(c - 1.5, 4)), "close": str(c), "volume": "50000000"}  # fmt: skip


def ibar(dt: str, c: float) -> dict[str, object]:
    return {"datetime": dt, "open": str(round(c - 0.3, 4)), "high": str(round(c + 0.5, 4)),
            "low": str(round(c - 0.5, 4)), "close": str(c), "volume": "120000"}  # fmt: skip


def main() -> None:
    write_cassette(
        P,
        "healthcheck",
        [
            interaction(
                f"{API}/api_usage",
                {},
                {"timestamp": "2026-11-20 15:00:00", "current_usage": 42, "plan_limit": 800},
            )
        ],
    )

    write_cassette(
        P,
        "bars.daily",
        [
            interaction(
                f"{API}/time_series",
                {
                    "symbol": "AAPL",
                    "interval": "1day",
                    "start_date": "2026-11-02",
                    "end_date": "2026-11-06",
                    "outputsize": 5000,
                    "order": "ASC",
                },
                {
                    "meta": {
                        "symbol": "AAPL",
                        "interval": "1day",
                        "currency": "USD",
                        "exchange_timezone": "America/New_York",
                        "exchange": "NASDAQ",
                        "type": "Common Stock",
                    },
                    "values": [
                        bar("2026-11-02", 225.1),
                        bar("2026-11-03", 226.4),
                        bar("2026-11-04", 224.9),
                        bar("2026-11-05", 227.3),
                        bar("2026-11-06", 228.0),
                    ],
                    "status": "ok",
                },
            )
        ],
    )

    write_cassette(
        P,
        "bars.intraday",
        [
            interaction(
                f"{API}/time_series",
                {
                    "symbol": "AAPL",
                    "interval": "5min",
                    "start_date": "2026-11-20 14:30:00",
                    "end_date": "2026-11-20 15:00:00",
                    "outputsize": 5000,
                    "order": "ASC",
                },
                {
                    "meta": {
                        "symbol": "AAPL",
                        "interval": "5min",
                        "currency": "USD",
                        "exchange_timezone": "America/New_York",
                        "exchange": "NASDAQ",
                        "type": "Common Stock",
                    },
                    "values": [
                        ibar("2026-11-20 09:30:00", 229.5),
                        ibar("2026-11-20 09:35:00", 230.1),
                    ],
                    "status": "ok",
                },
            )
        ],
    )

    write_cassette(
        P,
        "quotes.snapshot",
        [
            interaction(
                f"{API}/quote",
                {"symbol": "AAPL,MSFT"},
                {
                    "AAPL": {
                        "symbol": "AAPL",
                        "name": "Apple Inc",
                        "exchange": "NASDAQ",
                        "mic_code": "XNGS",
                        "currency": "USD",
                        "datetime": "2026-11-20 14:59:59",
                        "exchange_timezone": "America/New_York",
                        "open": "229.30000",
                        "high": "232.00000",
                        "low": "228.60000",
                        "close": "231.40000",
                        "volume": "55000000",
                        "previous_close": "228.90000",
                        "change": "2.50000",
                        "percent_change": "1.09220",
                        "is_market_open": True,
                        "status": "ok",
                    },
                    "MSFT": {
                        "symbol": "MSFT",
                        "name": "Microsoft Corporation",
                        "exchange": "NASDAQ",
                        "mic_code": "XNGS",
                        "currency": "USD",
                        "datetime": "2026-11-20 14:59:59",
                        "exchange_timezone": "America/New_York",
                        "open": "448.00000",
                        "high": "453.20000",
                        "low": "447.90000",
                        "close": "452.10000",
                        "volume": "22000000",
                        "previous_close": "447.60000",
                        "change": "4.50000",
                        "percent_change": "1.00536",
                        "is_market_open": True,
                        "status": "ok",
                    },
                },
            )
        ],
    )

    write_cassette(
        P,
        "reference.profile",
        [
            interaction(
                f"{API}/profile",
                {"symbol": "AAPL"},
                {
                    "symbol": "AAPL",
                    "name": "Apple Inc",
                    "exchange": "NASDAQ",
                    "sector": "Technology",
                    "industry": "Consumer Electronics",
                    "website": "https://www.apple.com",
                    "description": "Synthetic fixture description of Apple Inc.",
                    "CEO": "Timothy D. Cook",
                    "country": "United States",
                    "employees": "154000",
                    "address": "One Apple Park Way, Cupertino, California 94025",
                },
            )
        ],
    )

    write_cassette(
        P,
        "reference.search",
        [
            interaction(
                f"{API}/symbol_search",
                {"symbol": "apple", "outputsize": 60},
                {
                    "data": [
                        {
                            "symbol": "AAPL",
                            "instrument_name": "Apple Inc",
                            "exchange": "NASDAQ",
                            "mic_code": "XNGS",
                            "exchange_timezone": "America/New_York",
                            "instrument_type": "Common Stock",
                            "country": "United States",
                            "currency": "USD",
                        },
                        {
                            "symbol": "APLE",
                            "instrument_name": "Apple Hospitality REIT Inc",
                            "exchange": "NYSE",
                            "mic_code": "XNYS",
                            "exchange_timezone": "America/New_York",
                            "instrument_type": "Common Stock",
                            "country": "United States",
                            "currency": "USD",
                        },
                        {
                            "symbol": "AAPL.XETRA",
                            "instrument_name": "Apple Inc (XETRA)",
                            "exchange": "XETRA",
                            "mic_code": "XETR",
                            "exchange_timezone": "Europe/Berlin",
                            "instrument_type": "Common Stock",
                            "country": "Germany",
                            "currency": "EUR",
                        },
                    ],
                    "status": "ok",
                },
            )
        ],
    )


if __name__ == "__main__":
    main()
