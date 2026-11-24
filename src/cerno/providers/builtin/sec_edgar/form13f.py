# SPDX-License-Identifier: AGPL-3.0-or-later
"""SEC's quarterly Form 13F data sets (EQ-70): the listing page and the ZIP files.

Each ZIP holds tab-separated UTF-8 tables keyed by ACCESSION_NUMBER (SEC's
`form_13f_readme.pdf`): SUBMISSION (filer CIK, form, period, filing date), COVERPAGE
(manager name, amendment type) and INFOTABLE (one row per position). Only holdings
reports (13F-HR, 13F-HR/A) are read, and only share positions (SSHPRNAMTTYPE = SH) that
aren't options (no PUTCALL). VALUE is in dollars for filings from 3 January 2023 and in
thousands before.

Everything here is synchronous and bounded in memory: the cover tables are small (one
row per report); INFOTABLE is read row by row and handed out in batches.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Generator, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import IO
from zoneinfo import ZoneInfo

from cerno.plugin_sdk import ProviderError
from cerno.plugin_sdk.schemas import Form13FBatch, Form13FDataset, Form13FFiling, Form13FHolding

LISTING_URL = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
BATCH = 5_000
"""Holdings per streamed batch."""
MAX_ZIP_BYTES = 400_000_000
"""Recent files are ~100 MB; refuse anything far larger than that."""
DOLLARS_SINCE = date(2023, 1, 3)
NEW_YORK = ZoneInfo("America/New_York")
FORMS = frozenset({"13F-HR", "13F-HR/A"})
AMENDMENT_TYPES = {"RESTATEMENT": "restatement", "NEW HOLDINGS": "new_holdings"}

_MONTHS = {
    m: i
    for i, m in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1
    )
}
_RANGE = re.compile(
    r'href="(?P<href>/files/[^"]*?/(?P<id>(?P<a>\d{2}[a-z]{3}\d{4})-(?P<b>\d{2}[a-z]{3}\d{4}))'
    r'_form13f\.zip)"',
    re.IGNORECASE,
)
_TAGS = re.compile(r"<[^>]+>")
_QUARTER = re.compile(
    r'href="(?P<href>/files/[^"]*?/(?P<id>(?P<y>\d{4})q(?P<q>[1-4]))_form13f\.zip)"',
    re.IGNORECASE,
)
_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(KB|MB|GB)", re.IGNORECASE)
_CUSIP = re.compile(r"^[0-9A-Z]{8}[0-9]$")


@dataclass(frozen=True, slots=True)
class Listed:
    dataset: Form13FDataset
    path: str
    """Path on www.sec.gov."""


def parse_day(text: str) -> date:
    """`14-AUG-2026` (the data sets' date format) or `14aug2026` (file names)."""
    raw = text.strip().replace("-", "").upper()
    match = re.fullmatch(r"(\d{2})([A-Z]{3})(\d{4})", raw)
    if not match or match.group(2) not in _MONTHS:
        raise ValueError(f"not a 13F date: {text!r}")
    return date(int(match.group(3)), _MONTHS[match.group(2)], int(match.group(1)))


def _size(html: str, end: int) -> int | None:
    """The file size printed after a link, before the next link (e.g. "96.05 MB")."""
    tail = html[end : end + 600].split("href=", 1)[0]
    match = _SIZE.search(_TAGS.sub(" ", tail))
    if not match:
        return None
    scale = {"KB": 1e3, "MB": 1e6, "GB": 1e9}[match.group(2).upper()]
    return round(float(match.group(1)) * scale)


def _quarter_range(year: int, quarter: int) -> tuple[date, date]:
    start = date(year, 3 * quarter - 2, 1)
    end_month = 3 * quarter
    next_start = date(year + (end_month == 12), end_month % 12 + 1, 1)
    return start, date.fromordinal(next_start.toordinal() - 1)


def parse_listing(html: str) -> list[Listed]:
    """Data set links on SEC's listing page, newest first (by last filing date)."""
    found: dict[str, Listed] = {}
    for m in _RANGE.finditer(html):
        try:
            start, end = parse_day(m.group("a")), parse_day(m.group("b"))
        except ValueError:
            continue
        ident = m.group("id").lower()
        label = f"13F filings {start.isoformat()} to {end.isoformat()}"
        found.setdefault(
            ident,
            Listed(
                Form13FDataset(
                    id=ident,
                    label=label,
                    filed_from=start,
                    filed_to=end,
                    size_bytes=_size(html, m.end()),
                ),
                m.group("href"),
            ),
        )
    for m in _QUARTER.finditer(html):
        ident = m.group("id").lower()
        start, end = _quarter_range(int(m.group("y")), int(m.group("q")))
        found.setdefault(
            ident,
            Listed(
                Form13FDataset(
                    id=ident,
                    label=f"13F filings {start.isoformat()} to {end.isoformat()}",
                    filed_from=start,
                    filed_to=end,
                ),
                m.group("href"),
            ),
        )
    return sorted(found.values(), key=lambda x: x.dataset.filed_to, reverse=True)


def _member(zf: zipfile.ZipFile, table: str) -> str:
    for name in zf.namelist():
        if Path(name).name.upper() == f"{table}.TSV":
            return name
    raise ProviderError(f"13F data set has no {table}.tsv")


def _rows(stream: IO[bytes]) -> Iterator[dict[str, str]]:
    text = io.TextIOWrapper(stream, encoding="utf-8", errors="replace", newline="")
    reader = csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE)
    header = next(reader, None)
    if header is None:
        return
    keys = [h.strip().upper() for h in header]
    for row in reader:
        if len(row) >= len(keys):
            yield {k: v.strip() for k, v in zip(keys, row, strict=False)}


def _filed_at(day: date) -> datetime:
    """Only the filing date is published: count a report as known at the end of that day
    (New York), which never puts it earlier than it was public."""
    return datetime.combine(day, time(23, 59, 59), NEW_YORK).astimezone(UTC)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def read_filings(zf: zipfile.ZipFile) -> dict[str, Form13FFiling]:
    """Holdings reports in the file, by accession."""
    names: dict[str, tuple[str, str | None]] = {}
    with zf.open(_member(zf, "COVERPAGE")) as f:
        for row in _rows(f):
            kind = AMENDMENT_TYPES.get(row.get("AMENDMENTTYPE", "").upper())
            names[row["ACCESSION_NUMBER"]] = (row.get("FILINGMANAGER_NAME", ""), kind)
    out: dict[str, Form13FFiling] = {}
    with zf.open(_member(zf, "SUBMISSION")) as f:
        for row in _rows(f):
            form = row.get("SUBMISSIONTYPE", "").upper()
            accession = row.get("ACCESSION_NUMBER", "")
            if form not in FORMS or not accession:
                continue
            try:
                period = parse_day(row["PERIODOFREPORT"])
                filed = parse_day(row["FILING_DATE"])
            except (KeyError, ValueError):
                continue
            name, kind = names.get(accession, ("", None))
            out[accession] = Form13FFiling(
                accession=accession,
                filer_cik=row.get("CIK", "").lstrip("0") or "0",
                filer_name=name or f"CIK {row.get('CIK', '')}",
                form=form,
                period=period,
                filed_at=_filed_at(filed),
                amendment_type=kind if form.endswith("/A") else None,  # type: ignore[arg-type]
            )
    return out


def read_holdings(
    zf: zipfile.ZipFile, filings: dict[str, Form13FFiling]
) -> Iterator[list[Form13FHolding]]:
    """Share positions of the given reports, in batches of `BATCH`."""
    batch: list[Form13FHolding] = []
    with zf.open(_member(zf, "INFOTABLE")) as f:
        for row in _rows(f):
            filing = filings.get(row.get("ACCESSION_NUMBER", ""))
            if filing is None:
                continue
            if row.get("SSHPRNAMTTYPE", "").upper() != "SH" or row.get("PUTCALL"):
                continue
            cusip = row.get("CUSIP", "").upper()
            shares = _number(row.get("SSHPRNAMT", ""))
            value = _number(row.get("VALUE", ""))
            if not _CUSIP.match(cusip) or shares is None or shares <= 0 or value is None:
                continue
            if filing.filed_at.astimezone(NEW_YORK).date() < DOLLARS_SINCE:
                value *= 1000
            batch.append(
                Form13FHolding(
                    accession=filing.accession,
                    cusip=cusip,
                    figi=row.get("FIGI") or None,
                    issuer_name=row.get("NAMEOFISSUER", ""),
                    title_of_class=row.get("TITLEOFCLASS") or None,
                    shares=shares,
                    value_usd=value,
                )
            )
            if len(batch) >= BATCH:
                yield batch
                batch = []
    if batch:
        yield batch


def batches(path: Path) -> Generator[Form13FBatch]:
    """All of one downloaded data set: first the reports, then their holdings."""
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ProviderError("SEC's 13F file is not a valid ZIP") from exc
    with zf:
        filings = read_filings(zf)
        yield Form13FBatch(filings=list(filings.values()))
        for chunk in read_holdings(zf, filings):
            yield Form13FBatch(holdings=chunk)
