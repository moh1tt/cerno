# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shrink recorded SEC cassettes: keep only a handful of rows of SEC's ticker list."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

KEEP = {"AAPL", "MSFT", "NVDA", "APLE", "AAPG", "BRK-B", "TSM", "XOM"}
TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"


def main() -> None:
    for path in (Path(__file__).parent / "cassettes" / "sec_edgar").glob("*.yaml"):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        changed = False
        for interaction in doc["interactions"]:
            if interaction["request"]["uri"] != TICKERS_URL:
                continue
            body = interaction["response"]["body"]
            payload = json.loads(body["string"])
            payload["data"] = [row for row in payload["data"] if row[2] in KEEP]
            body["string"] = json.dumps(payload)
            interaction["response"]["headers"].pop("Content-Length", None)
            changed = True
        if changed:
            path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
            print(f"trimmed {path.name}")


if __name__ == "__main__":
    main()
