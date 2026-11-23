# SPDX-License-Identifier: AGPL-3.0-or-later
"""Refresh `data/universe/sp500.csv` from a public source (MD-14).

Source: the constituents table of Wikipedia's "List of S&P 500 companies" (ticker,
company, date added, SEC CIK). Only those factual columns are kept: no vendor
classification columns. The page revision is recorded in `sp500.source.json` so every
change to the list can be traced back to the page it came from.

    uv run python scripts/update_sp500.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

import httpx

PAGE = "List_of_S&P_500_companies"
API = "https://en.wikipedia.org/w/api.php"
OUT = Path(__file__).resolve().parents[1] / "data" / "universe"
USER_AGENT = "cerno-sp500-updater/1.0 (https://github.com/moh1tt/cerno)"


class TableParser(HTMLParser):
    """Collects the cell text of the table with `id="constituents"`."""

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0  # >0 while inside the constituents table
        self.rows: list[list[str]] = []
        self.cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            if self.depth or dict(attrs).get("id") == "constituents":
                self.depth += 1
        elif self.depth == 1 and tag == "tr":
            self.rows.append([])
        elif self.depth == 1 and tag in ("td", "th"):
            self.cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self.depth:
            self.depth -= 1
        elif self.depth == 1 and tag in ("td", "th") and self.cell is not None:
            self.rows[-1].append(" ".join("".join(self.cell).split()))
            self.cell = None

    def handle_data(self, data: str) -> None:
        if self.cell is not None:
            self.cell.append(data)


def parse(html: str) -> list[dict[str, str]]:
    parser = TableParser()
    parser.feed(html)
    header, *body = [r for r in parser.rows if r]
    col = {name: i for i, name in enumerate(header)}
    idx = {k: col[k] for k in ("Symbol", "Security", "Date added", "CIK")}
    out = []
    for row in body:
        ticker = row[idx["Symbol"]].strip().upper().replace(".", "-")
        added = row[idx["Date added"]].strip()
        cik = row[idx["CIK"]].strip()
        if not re.fullmatch(r"[A-Z0-9-]+", ticker) or not cik.isdigit():
            raise ValueError(f"unexpected row: {row}")
        out.append(
            {
                "ticker": ticker,
                "cik": f"{int(cik):010d}",
                "name": row[idx["Security"]].strip(),
                "added": added if re.fullmatch(r"\d{4}-\d{2}-\d{2}", added) else "",
            }
        )
    return sorted(out, key=lambda r: r["ticker"])


def main() -> int:
    params = {
        "action": "parse",
        "page": PAGE,
        "prop": "text|revid",
        "format": "json",
        "formatversion": "2",
    }
    resp = httpx.get(API, params=params, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    body = resp.json()["parse"]
    rows = parse(body["text"])
    if not 490 <= len(rows) <= 520:
        print(f"refusing to write: {len(rows)} constituents looks wrong", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "sp500.csv").open("w", newline="", encoding="utf-8") as f:
        fields = ["ticker", "cik", "name", "added"]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    source = {
        "source": f"https://en.wikipedia.org/wiki/{PAGE}",
        "revision": body["revid"],
        "permalink": f"https://en.wikipedia.org/w/index.php?oldid={body['revid']}",
        "retrieved": datetime.now(UTC).date().isoformat(),
        "columns": "ticker, company name, date added, SEC CIK",
    }
    (OUT / "sp500.source.json").write_text(
        json.dumps(source, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {len(rows)} constituents from revision {body['revid']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
