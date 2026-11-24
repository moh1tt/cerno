# SPDX-License-Identifier: AGPL-3.0-or-later
"""Split a filing's text into its Items for the inline reader (EQ-81).

Headings are lines that start with "Item N." (optionally "Part II, Item 1A."). Tables of
contents repeat every heading, so each Item keeps the occurrence followed by the most text:
the real section, not its contents line. 10-Q Items repeat across Parts I and II, so there
the Part is part of the id ("II-1A")."""

from __future__ import annotations

import re
from dataclasses import dataclass

from cerno.filings.forms import base_form

_ITEM = re.compile(
    r"^(?:part\s+(?P<part>iv|i{1,3})\b[\s.,:;\u2013\u2014-]*)?"
    r"item\s+(?P<num>\d{1,2}(?:\.\d{2})?[a-d]?)\b\s*[.:\u2013\u2014-]?\s*(?P<title>.*)$",
    re.IGNORECASE,
)
_PART = re.compile(r"^part\s+(?P<part>iv|i{1,3})\b[\s.,:;\u2013\u2014-]*(?P<rest>.*)$", re.I)
MAX_HEADING = 160
"""Longer lines are prose that happens to start with "Item", not headings."""

TEN_K: dict[str, str] = {
    "1": "Business",
    "1A": "Risk Factors",
    "1B": "Unresolved Staff Comments",
    "1C": "Cybersecurity",
    "2": "Properties",
    "3": "Legal Proceedings",
    "4": "Mine Safety Disclosures",
    "5": "Market for Common Equity",
    "6": "[Reserved]",
    "7": "Management's Discussion and Analysis",
    "7A": "Market Risk Disclosures",
    "8": "Financial Statements",
    "9": "Changes in Accountants",
    "9A": "Controls and Procedures",
    "9B": "Other Information",
    "9C": "Foreign Jurisdiction Inspections",
    "10": "Directors and Governance",
    "11": "Executive Compensation",
    "12": "Security Ownership",
    "13": "Relationships and Related Transactions",
    "14": "Accountant Fees",
    "15": "Exhibits",
    "16": "Form 10-K Summary",
}
TEN_Q: dict[str, str] = {
    "I-1": "Financial Statements",
    "I-2": "Management's Discussion and Analysis",
    "I-3": "Market Risk Disclosures",
    "I-4": "Controls and Procedures",
    "II-1": "Legal Proceedings",
    "II-1A": "Risk Factors",
    "II-2": "Unregistered Sales and Repurchases",
    "II-3": "Defaults upon Senior Securities",
    "II-4": "Mine Safety Disclosures",
    "II-5": "Other Information",
    "II-6": "Exhibits",
}
RISK_FACTORS = {"10-K": "1A", "10-Q": "II-1A"}
"""Section id of Risk Factors per base form."""


@dataclass(frozen=True, slots=True)
class Section:
    id: str
    """"1A", "II-1A", "2.02"; "cover" for text before the first Item."""
    label: str
    text: str


@dataclass(frozen=True, slots=True)
class _Heading:
    line: int
    id: str
    title: str


def _headings(lines: list[str], by_part: bool) -> list[_Heading]:
    out: list[_Heading] = []
    part = ""
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or len(line) > MAX_HEADING:
            continue
        if (p := _PART.match(line)) and not _ITEM.match(p["rest"] or ""):
            part = p["part"].upper()
            continue
        m = _ITEM.match(line)
        if not m:
            continue
        if m["part"]:
            part = m["part"].upper()
        num = m["num"].upper()
        title = m["title"].strip(" .:\u2013\u2014-")
        if not title:  # "Item 1A." with the title on the next line
            title = next((s.strip() for s in lines[i + 1 : i + 3] if s.strip()), "")
            title = title if len(title) <= MAX_HEADING else ""
        out.append(_Heading(i, f"{part}-{num}" if by_part and part else num, title))
    return out


def _span(headings: list[_Heading], k: int, lines: list[str]) -> int:
    end = headings[k + 1].line if k + 1 < len(headings) else len(lines)
    return sum(len(s) for s in lines[headings[k].line : end])


def split(text: str, form: str) -> list[Section]:
    """Sections in document order; one "document" section when no Items are found."""
    base = base_form(form)
    labels = TEN_Q if base.startswith("10-Q") else TEN_K if base.startswith("10-K") else {}
    lines = text.split("\n")
    headings = _headings(lines, by_part=base.startswith("10-Q"))
    best: dict[str, tuple[int, int]] = {}  # id -> (span, index into headings)
    for k, h in enumerate(headings):
        span = _span(headings, k, lines)
        if h.id not in best or span > best[h.id][0]:
            best[h.id] = (span, k)
    chosen = sorted((headings[k] for _, k in best.values()), key=lambda h: h.line)
    if not chosen:
        return [Section("document", "Document", text.strip())]
    sections: list[Section] = []
    cover = "\n".join(lines[: chosen[0].line]).strip()
    if cover:
        sections.append(Section("cover", "Cover", cover))
    for k, h in enumerate(chosen):
        end = chosen[k + 1].line if k + 1 < len(chosen) else len(lines)
        body = "\n".join(lines[h.line : end]).strip()
        name = labels.get(h.id) or h.title or "Item"
        sections.append(Section(h.id, f"Item {h.id.split('-')[-1]} · {name}", body))
    return sections


def risk_factors(sections: list[Section], form: str) -> Section | None:
    base = base_form(form)
    kind = "10-Q" if base.startswith("10-Q") else "10-K" if base.startswith("10-K") else None
    wanted = RISK_FACTORS.get(kind or "")
    return next((s for s in sections if s.id == wanted), None) if wanted else None
