# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure parsers from SEC EDGAR JSON/XML/HTML into normalized SDK models.

No I/O here, so every rule (period classification, point-in-time stamps, Form 4
signs) is unit-tested against small hand-written payloads.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from html.parser import HTMLParser
from typing import Any
from zoneinfo import ZoneInfo

from cerno.plugin_sdk.schemas import (
    Filing,
    FundamentalFact,
    InsiderTransaction,
    LatestFiling,
    PeriodType,
    Profile,
    SecurityRef,
    SharesOutstanding,
)

NEW_YORK = ZoneInfo("America/New_York")
ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
SHARES_CONCEPT = "dei:EntityCommonStockSharesOutstanding"


def normalize_symbol(symbol: str) -> str:
    """SEC writes share classes with a dash (`BRK-B`); accept `BRK.B` and `brk/b` too."""
    return re.sub(r"[./]", "-", symbol.strip().upper())


def cik10(cik: int | str) -> str:
    return str(int(cik)).zfill(10)


# --- reference ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TickerRow:
    symbol: str
    cik: int
    name: str
    exchange: str | None

    def ref(self) -> SecurityRef:
        return SecurityRef(
            symbol=self.symbol, name=self.name, exchange=self.exchange, cik=cik10(self.cik)
        )


def parse_tickers(payload: Mapping[str, Any]) -> dict[str, TickerRow]:
    """`company_tickers_exchange.json` → rows by symbol (first listing wins)."""
    fields: list[str] = payload["fields"]
    idx = {name: fields.index(name) for name in ("cik", "name", "ticker", "exchange")}
    rows: dict[str, TickerRow] = {}
    for raw in payload["data"]:
        ticker = raw[idx["ticker"]]
        if not ticker:
            continue
        symbol = normalize_symbol(str(ticker))
        if symbol not in rows:
            rows[symbol] = TickerRow(
                symbol, int(raw[idx["cik"]]), str(raw[idx["name"]]), raw[idx["exchange"]] or None
            )
    return rows


def search_tickers(rows: Iterable[TickerRow], query: str, limit: int) -> list[SecurityRef]:
    """Exact symbol, then symbol prefix, then name prefix, then name substring."""
    q = query.strip().upper()
    sym = normalize_symbol(query)
    ranked: list[tuple[int, int, TickerRow]] = []
    for order, row in enumerate(rows):
        name = row.name.upper()
        if row.symbol == sym:
            rank = 0
        elif row.symbol.startswith(sym):
            rank = 1
        elif name.startswith(q):
            rank = 2
        elif q in name:
            rank = 3
        else:
            continue
        ranked.append((rank, order, row))
    ranked.sort(key=lambda t: (t[0], t[1]))
    return [row.ref() for _, _, row in ranked[:limit]]


def parse_profile(symbol: str, sub: Mapping[str, Any]) -> Profile:
    business = (sub.get("addresses") or {}).get("business") or {}
    # The flag is often null; EDGAR's non-US location codes all contain a digit (e.g. P7).
    code = str(business.get("stateOrCountry") or "")
    foreign = bool(business.get("isForeignLocation")) or any(ch.isdigit() for ch in code)
    country = (
        (business.get("country") or business.get("stateOrCountryDescription")) if foreign else "US"
    )
    exchanges = [e for e in sub.get("exchanges") or [] if e]
    return Profile(
        symbol=symbol,
        name=sub["name"],
        cik=cik10(sub["cik"]),
        exchange=exchanges[0] if exchanges else None,
        country=country or None,
        sic=str(sub["sic"]) if sub.get("sic") else None,
        industry=sub.get("sicDescription") or None,
        description=sub.get("description") or None,
        website=sub.get("website") or None,
    )


# --- filings --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilingRow:
    accession: str
    form: str
    filing_date: date
    filed_at: datetime
    report_date: date | None
    primary_document: str
    description: str | None


def _parse_dt(value: str | None, fallback: date) -> datetime:
    if value:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    return end_of_day_et(fallback)


def recent_filings(sub: Mapping[str, Any]) -> list[FilingRow]:
    """The `filings.recent` columns of a submissions document, newest first."""
    r = sub["filings"]["recent"]
    rows: list[FilingRow] = []
    for i, accession in enumerate(r["accessionNumber"]):
        filing_date = date.fromisoformat(r["filingDate"][i])
        report = r["reportDate"][i] if i < len(r.get("reportDate", [])) else ""
        rows.append(
            FilingRow(
                accession=accession,
                form=r["form"][i],
                filing_date=filing_date,
                filed_at=_parse_dt(r["acceptanceDateTime"][i], filing_date),
                report_date=date.fromisoformat(report) if report else None,
                primary_document=r["primaryDocument"][i],
                description=r["primaryDocDescription"][i] or None,
            )
        )
    rows.sort(key=lambda f: f.filed_at, reverse=True)
    return rows


def filing_url(cik: int | str, row: FilingRow) -> str:
    folder = f"{ARCHIVES}/{int(cik)}/{row.accession.replace('-', '')}"
    if row.primary_document:
        return f"{folder}/{row.primary_document}"
    return f"{folder}/{row.accession}-index.htm"


def to_filing(cik: int | str, row: FilingRow) -> Filing:
    return Filing(
        accession=row.accession,
        form=row.form,
        filed_at=row.filed_at,
        period_of_report=row.report_date,
        url=filing_url(cik, row),
        description=row.description,
    )


ATOM = "{http://www.w3.org/2005/Atom}"
_FEED_TITLE = re.compile(
    r"^(?P<form>.+?) - (?P<name>.+) \((?P<cik>\d{1,10})\) \((?P<role>[^)]+)\)$"
)
_ACCESSION = re.compile(r"accession-number=(\d{10}-\d{2}-\d{6})")
FEED_ROLES = frozenset({"Filer", "Subject"})
"""The company a filing is by or about; "Reporting"/"Filed by" entries name other parties."""


def current_feed(body: bytes) -> list[LatestFiling]:
    """SEC's "latest filings" Atom feed (`browse-edgar?action=getcurrent`), in feed order
    (newest first). `filed_at` is the acceptance time."""
    root = ET.fromstring(body)  # noqa: S314 - SEC's own feed; expat refuses entity bombs
    out: list[LatestFiling] = []
    for entry in root.iter(f"{ATOM}entry"):
        title = _FEED_TITLE.match((entry.findtext(f"{ATOM}title") or "").strip())
        accession = _ACCESSION.search(entry.findtext(f"{ATOM}id") or "")
        updated = entry.findtext(f"{ATOM}updated")
        link = entry.find(f"{ATOM}link")
        category = entry.find(f"{ATOM}category")
        if not (title and accession and updated) or title["role"] not in FEED_ROLES:
            continue
        accepted = datetime.fromisoformat(updated.strip())
        if accepted.tzinfo is None:
            accepted = accepted.replace(tzinfo=NEW_YORK)
        form = (category.get("term") if category is not None else None) or title["form"]
        out.append(
            LatestFiling(
                accession=accession[1],
                form=form.strip(),
                filed_at=accepted,
                url=(link.get("href") if link is not None else None)
                or f"{ARCHIVES}/{int(title['cik'])}/{accession[1].replace('-', '')}/",
                cik=str(int(title["cik"])),
                company=title["name"].strip(),
            )
        )
    return out


def raw_ownership_xml_url(cik: int | str, row: FilingRow) -> str:
    """Form 4 `primaryDocument` points at the XSL rendering; the raw XML drops that folder."""
    doc = re.sub(r"^xslF345X\d+/", "", row.primary_document)
    return f"{ARCHIVES}/{int(cik)}/{row.accession.replace('-', '')}/{doc}"


# --- XBRL facts -----------------------------------------------------------------------


def end_of_day_et(d: date) -> datetime:
    """Company-facts only carry a filing *date*; treat it as public at 23:59:59 New York.

    Conservative for point-in-time queries: a fact is never visible before its filing day ends.
    """
    return datetime.combine(d, time(23, 59, 59), NEW_YORK).astimezone(UTC)


def classify_period(start: date | None, end: date) -> PeriodType | None:
    """Instant, quarter (≈3 months), year to date (≈6 or 9 months) or year (≈12 months);
    other durations → None."""
    if start is None:
        return PeriodType.INSTANT
    days = (end - start).days + 1
    if 80 <= days <= 100:
        return PeriodType.QUARTERLY
    if 170 <= days <= 190 or 260 <= days <= 280:
        return PeriodType.YTD
    if 350 <= days <= 380:
        return PeriodType.ANNUAL
    return None


def concept_facts(
    concept: str, units: Mapping[str, Iterable[Mapping[str, Any]]], period: PeriodType | None
) -> Iterator[FundamentalFact]:
    """Facts for one concept as reported in every filing (comparatives included, for PIT)."""
    seen: set[tuple[str, str | None, str, str | None]] = set()
    for unit, entries in units.items():
        for e in entries:
            start = date.fromisoformat(e["start"]) if e.get("start") else None
            end = date.fromisoformat(e["end"])
            kind = classify_period(start, end)
            if kind is None or (period is not None and kind is not period):
                continue
            key = (unit, e.get("start"), e["end"], e.get("accn"))
            if key in seen:
                continue
            seen.add(key)
            yield FundamentalFact(
                concept=concept,
                value=float(e["val"]),
                unit=unit,
                period_type=kind,
                period_start=start,
                period_end=end,
                fiscal_year=e.get("fy"),
                fiscal_period=e.get("fp"),
                filed_at=end_of_day_et(date.fromisoformat(e["filed"])),
                form=e.get("form"),
                accession=e.get("accn"),
            )


def company_facts(
    payload: Mapping[str, Any], concepts: Iterable[str], period: PeriodType | None
) -> list[FundamentalFact]:
    """`companyfacts` document → facts, optionally limited to `concepts` (`taxonomy:Tag`)."""
    wanted = set(concepts)
    out: list[FundamentalFact] = []
    for taxonomy, tags in (payload.get("facts") or {}).items():
        for tag, body in tags.items():
            concept = f"{taxonomy}:{tag}"
            if wanted and concept not in wanted:
                continue
            out.extend(concept_facts(concept, body.get("units") or {}, period))
    return out


def split_concept(concept: str) -> tuple[str, str]:
    taxonomy, _, tag = concept.rpartition(":")
    return (taxonomy or "us-gaap"), tag


def shares_outstanding(payload: Mapping[str, Any]) -> list[SharesOutstanding]:
    """Cover-page share counts. Multi-class issuers report one value per class per filing;
    those are summed into one total per (filing, as-of date)."""
    totals: dict[tuple[str | None, str], tuple[float, str]] = {}
    for e in (payload.get("units") or {}).get("shares", []):
        key = (e.get("accn"), e["end"])
        prev = totals.get(key, (0.0, e["filed"]))[0]
        totals[key] = (prev + float(e["val"]), e["filed"])
    rows = [
        SharesOutstanding(
            as_of=date.fromisoformat(end),
            shares=value,
            filed_at=end_of_day_et(date.fromisoformat(filed)),
        )
        for (_, end), (value, filed) in totals.items()
    ]
    rows.sort(key=lambda r: (r.as_of, r.filed_at or datetime.min.replace(tzinfo=UTC)))
    return rows


# --- Form 4 ---------------------------------------------------------------------------


def _text(node: ET.Element | None, path: str) -> str | None:
    if node is None:
        return None
    found = node.find(path)
    if found is None or found.text is None:
        return None
    value = found.text.strip()
    return value or None


def _num(node: ET.Element, path: str) -> float | None:
    value = _text(node, path)
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def parse_form4(xml_text: str, filed_at: datetime, accession: str) -> list[InsiderTransaction]:
    """Non-derivative transactions of a Form 4. Shares are negative for dispositions (D)."""
    # EDGAR ownership XML: no DTD or external entities; stdlib expat refuses entity expansion
    # bombs (Python ≥ 3.12 bundles expat ≥ 2.6).
    root = ET.fromstring(xml_text)  # noqa: S314
    owner = root.find("reportingOwner")
    name = _text(owner, "reportingOwnerId/rptOwnerName") or "Unknown"
    rel = owner.find("reportingOwnerRelationship") if owner is not None else None
    title = _text(rel, "officerTitle")
    if title is None and rel is not None:
        flags = {"isDirector": "Director", "isTenPercentOwner": "10% Owner", "isOther": "Other"}
        title = next(
            (label for tag, label in flags.items() if _text(rel, tag) in {"1", "true"}), None
        )
    out: list[InsiderTransaction] = []
    for tx in root.iterfind("nonDerivativeTable/nonDerivativeTransaction"):
        tx_date = _text(tx, "transactionDate/value")
        code = _text(tx, "transactionCoding/transactionCode")
        shares = _num(tx, "transactionAmounts/transactionShares/value")
        if tx_date is None or code is None or shares is None:
            continue
        if _text(tx, "transactionAmounts/transactionAcquiredDisposedCode/value") == "D":
            shares = -shares
        out.append(
            InsiderTransaction(
                insider_name=name,
                title=title,
                transaction_date=date.fromisoformat(tx_date[:10]),
                code=code,
                shares=shares,
                price=_num(tx, "transactionAmounts/transactionPricePerShare/value"),
                shares_after=_num(
                    tx, "postTransactionAmounts/sharesOwnedFollowingTransaction/value"
                ),
                filed_at=filed_at,
                accession=accession,
            )
        )
    return out


# --- documents ------------------------------------------------------------------------

_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "title"}
)
_SKIP_TAGS = frozenset({"script", "style", "head", "ix:header"})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = (
        re.sub(r"[ \t\r\f\v\xa0]+", " ", line).strip() for line in "".join(parser.parts).split("\n")
    )
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
