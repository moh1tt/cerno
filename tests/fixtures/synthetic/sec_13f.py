# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic SEC Form 13F data set fixtures (invented managers, CUSIPs and numbers).

The listing page and ZIP follow SEC's documented layout (`form_13f_readme.pdf`): tab-
separated UTF-8 tables SUBMISSION, COVERPAGE and INFOTABLE keyed by ACCESSION_NUMBER.

Regenerate: `uv run python tests/fixtures/synthetic/sec_13f.py`
"""

from __future__ import annotations

import io
import zipfile
from typing import Any

import yaml
from cassette import ROOT

LISTING = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
PATH = "/files/structureddata/data/form-13f-data-sets/"
NEWEST = "01jun2026-31aug2026"
OLDER = "01mar2026-31may2026"

SUBMISSION = [
    ("ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"),
    ("0000000001-26-000001", "01-AUG-2026", "13F-HR", "0000000001", "30-JUN-2026"),
    ("0000000002-26-000001", "05-AUG-2026", "13F-HR", "0000000002", "30-JUN-2026"),
    ("0000000002-26-000002", "20-AUG-2026", "13F-HR/A", "0000000002", "30-JUN-2026"),
    ("0000000003-26-000001", "10-AUG-2026", "13F-NT", "0000000003", "30-JUN-2026"),
]
COVERPAGE = [
    ("ACCESSION_NUMBER", "REPORTCALENDARORQUARTER", "ISAMENDMENT", "AMENDMENTNO",
     "AMENDMENTTYPE", "FILINGMANAGER_NAME", "REPORTTYPE"),
    ("0000000001-26-000001", "30-JUN-2026", "", "", "", "SYNTHETIC CAPITAL LLC",
     "13F HOLDINGS REPORT"),
    ("0000000002-26-000001", "30-JUN-2026", "", "", "", "EXAMPLE ADVISORS LP",
     "13F HOLDINGS REPORT"),
    ("0000000002-26-000002", "30-JUN-2026", "Y", "1", "NEW HOLDINGS", "EXAMPLE ADVISORS LP",
     "13F HOLDINGS REPORT"),
    ("0000000003-26-000001", "30-JUN-2026", "", "", "", "NOTICE ONLY TRUST", "13F NOTICE"),
]  # fmt: skip
INFOTABLE = [
    ("ACCESSION_NUMBER", "INFOTABLE_SK", "NAMEOFISSUER", "TITLEOFCLASS", "CUSIP", "FIGI",
     "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL", "INVESTMENTDISCRETION",
     "OTHERMANAGER", "VOTING_AUTH_SOLE", "VOTING_AUTH_SHARED", "VOTING_AUTH_NONE"),
    ("0000000001-26-000001", "1", "SYNTHETIC APPLE INC", "COM", "S00000AA1", "", "2000000",
     "10000", "SH", "", "SOLE", "", "10000", "0", "0"),
    ("0000000001-26-000001", "2", "SYNTHETIC APPLE INC", "COM", "S00000AA1", "", "1000000",
     "5000", "SH", "", "DFND", "1", "5000", "0", "0"),
    ("0000000001-26-000001", "3", "SYNTHETIC APPLE INC", "CALL", "S00000AA1", "", "400000",
     "2000", "SH", "Call", "SOLE", "", "0", "0", "0"),
    ("0000000001-26-000001", "4", "SYNTHETIC BOND CO", "NOTE 2.5% 2030", "S00000CC3", "",
     "990000", "1000000", "PRN", "", "SOLE", "", "0", "0", "0"),
    ("0000000002-26-000001", "1", "SYNTHETIC APPLE INC", "COM", "S00000AA1", "BBG000SYNAAP",
     "800000", "4000", "SH", "", "SOLE", "", "4000", "0", "0"),
    ("0000000002-26-000002", "1", "SYNTHETIC HOLDINGS CL B", "CL B", "S00000BB2", "",
     "300000", "600", "SH", "", "SOLE", "", "600", "0", "0"),
    ("0000000003-26-000001", "1", "SYNTHETIC APPLE INC", "COM", "S00000AA1", "", "1",
     "1", "SH", "", "SOLE", "", "1", "0", "0"),
]  # fmt: skip


def tsv(rows: list[tuple[str, ...]]) -> str:
    return "".join("\t".join(r) + "\n" for r in rows)


def zip_bytes(
    submission: list[tuple[str, ...]] = SUBMISSION,
    coverpage: list[tuple[str, ...]] = COVERPAGE,
    infotable: list[tuple[str, ...]] = INFOTABLE,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("SUBMISSION.tsv", tsv(submission))
        zf.writestr("COVERPAGE.tsv", tsv(coverpage))
        zf.writestr("INFOTABLE.tsv", tsv(infotable))
        zf.writestr("FORM13F_metadata.json", "{}")
    return buf.getvalue()


def listing_html() -> str:
    return (
        "<html><body><table>"
        f'<tr><td><a href="{PATH}{NEWEST}_form13f.zip">2026 June July August 13F</a></td>'
        "<td>96.05 MB</td></tr>"
        f'<tr><td><a href="{PATH}{OLDER}_form13f.zip">2026 March April May 13F</a></td>'
        "<td>94.81 MB</td></tr>"
        '<tr><td><a href="/files/structureddata/data/form-13f-data-sets/2023q4_form13f.zip">'
        "2023 Q4 13F</a></td><td>70 MB</td></tr>"
        "</table></body></html>"
    )


def get(url: str, body: Any, content_type: str) -> dict[str, Any]:
    return {
        "request": {"body": "", "headers": {}, "method": "GET", "uri": url},
        "response": {
            "body": {"string": body},
            "headers": {"content-type": [content_type]},
            "status": {"code": 200, "message": "OK"},
        },
    }


def write(name: str, interactions: list[dict[str, Any]]) -> None:
    path = ROOT / "sec_edgar" / f"{name}.yaml"
    doc = {"interactions": interactions, "version": 1}
    path.write_text(yaml.safe_dump(doc, sort_keys=False, width=100), encoding="utf-8")


def main() -> None:
    page = get(LISTING, listing_html(), "text/html; charset=utf-8")
    write("ownership.13f_datasets", [page])
    write("ownership.13f_holdings", [
        page,
        get(f"https://www.sec.gov{PATH}{NEWEST}_form13f.zip", zip_bytes(), "application/zip"),
    ])  # fmt: skip


if __name__ == "__main__":
    main()
