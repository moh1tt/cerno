# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic OpenFIGI fixtures in the documented response shape (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/openfigi.py`
Reference: https://www.openfigi.com/api/documentation
"""

from __future__ import annotations

from cassette import interaction, write_cassette

API = "https://api.openfigi.com/v3/mapping"


def job(ticker: str) -> dict[str, str]:
    return {"idType": "TICKER", "idValue": ticker, "exchCode": "US"}


def cusip_job(cusip: str) -> dict[str, str]:
    return {"idType": "ID_CUSIP", "idValue": cusip, "exchCode": "US"}


def row(ticker: str, name: str, figi: str, type1: str, type2: str) -> dict[str, object]:
    return {"data": [{"figi": figi, "name": name, "ticker": ticker, "exchCode": "US",
                      "compositeFIGI": figi, "securityType": type1, "marketSector": "Equity",
                      "shareClassFIGI": "BBG0SYNTH" + figi[-3:], "securityType2": type2,
                      "securityDescription": ticker}]}  # fmt: skip


AAPL = row("AAPL", "SYNTHETIC APPLE INC", "BBG000SYNAAP", "Common Stock", "Common Stock")


def main() -> None:
    write_cassette("openfigi", "healthcheck", [
        interaction(API, {}, [AAPL], method="POST", request_body=[job("AAPL")]),
    ])  # fmt: skip
    write_cassette("openfigi", "reference.identifiers", [
        interaction(API, {}, [
            AAPL,
            row("TSM", "SYNTHETIC SEMI-SP ADR", "BBG000SYNTSM", "ADR", "Depositary Receipt"),
            row("SPY", "SYNTHETIC S&P 500 ETF", "BBG000SYNSPY", "ETP", "Mutual Fund"),
            row("BRK/B", "SYNTHETIC HOLDINGS-CL B", "BBG000SYNBRK", "Common Stock", "Common Stock"),
            {"warning": "No identifier found."},
        ], method="POST", request_body=[job(t) for t in ("AAPL", "TSM", "SPY", "BRK/B", "ZZZZQ")]),
    ])  # fmt: skip

    write_cassette("openfigi", "reference.cusip", [
        interaction(API, {}, [
            AAPL,
            row("BRK/B", "SYNTHETIC HOLDINGS-CL B", "BBG000SYNBRK", "Common Stock", "Common Stock"),
            {"warning": "No identifier found."},
        ], method="POST", request_body=[cusip_job(c) for c in CUSIPS]),
    ])  # fmt: skip


CUSIPS = ("S00000AA1", "S00000BB2", "S00000ZZ9")
"""Invented CUSIPs (synthetic Apple, synthetic Berkshire class B, unknown)."""


if __name__ == "__main__":
    main()
