# SPDX-License-Identifier: AGPL-3.0-or-later
# ruff: noqa: E501  (fixture data reads best one record per line)
"""Synthetic FRED fixtures in the documented response shapes (values are invented).

Regenerate: `uv run python tests/fixtures/synthetic/fred.py`
Reference: https://fred.stlouisfed.org/docs/api/fred/
The `api_key` parameter is scrubbed by the contract kit, so URIs here omit it.
"""

from __future__ import annotations

from cassette import interaction, write_cassette

API = "https://api.stlouisfed.org/fred"


def obs(day: str, value: str) -> dict[str, str]:
    return {
        "realtime_start": "2026-11-20",
        "realtime_end": "2026-11-20",
        "date": day,
        "value": value,
    }


def main() -> None:
    write_cassette("fred", "healthcheck", [interaction(
        f"{API}/series", {"file_type": "json", "series_id": "DGS10"},
        {"realtime_start": "2026-11-20", "realtime_end": "2026-11-20", "seriess": [
            {"id": "DGS10", "title": "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity",
             "frequency_short": "D", "units_short": "%", "observation_start": "1962-01-02"}]},
    )])  # fmt: skip
    write_cassette("fred", "macro.series", [interaction(
        f"{API}/series/observations",
        {"file_type": "json", "series_id": "DGS10", "observation_start": "2026-11-16", "observation_end": "2026-11-20"},
        {"realtime_start": "2026-11-20", "realtime_end": "2026-11-20", "observation_start": "2026-11-16",
         "observation_end": "2026-11-20", "units": "lin", "count": 5, "observations": [
             obs("2026-11-16", "4.21"), obs("2026-11-17", "4.18"), obs("2026-11-18", "."),
             obs("2026-11-19", "4.24"), obs("2026-11-20", "4.22")]},
    )])  # fmt: skip


if __name__ == "__main__":
    main()
