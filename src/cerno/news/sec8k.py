# SPDX-License-Identifier: AGPL-3.0-or-later
"""SEC 8-K item classification (NS-9, P2-01).

Maps SEC 8-K Item numbers to human-readable event types from NS-3.
"""

from __future__ import annotations

import re

# Maps Item number string → (event_type_id, label)
_ITEMS: dict[str, tuple[str, str]] = {
    "1.01": ("material_agreement", "Material definitive agreement"),
    "1.02": ("agreement_terminated", "Termination of material agreement"),
    "1.03": ("bankruptcy", "Bankruptcy or receivership"),
    "1.04": ("mine_safety", "Mine safety reporting"),
    "1.05": ("cybersecurity", "Cyber incident"),
    "2.01": ("acquisition_disposal", "Completion of acquisition or disposal"),
    "2.02": ("earnings_results", "Results of operations"),
    "2.03": ("obligation_created", "Creation of direct financial obligation"),
    "2.04": ("obligation_accelerated", "Triggering events accelerating obligation"),
    "2.05": ("cost_associated", "Cost associated with exit or disposal"),
    "2.06": ("material_impairment", "Material impairment"),
    "3.01": ("delisting", "Notice of delisting"),
    "3.02": ("unregistered_securities", "Unregistered equity securities"),
    "3.03": ("shareholder_rights_modified", "Material modification to rights of security holders"),
    "4.01": ("auditor_change", "Changes in registrant's certifying accountant"),
    "4.02": ("financial_statements", "Non-reliance on previously issued financial statements"),
    "5.01": ("control_change", "Changes in control of registrant"),
    "5.02": ("executive_change", "Departure/appointment of directors or officers"),
    "5.03": ("charter_change", "Amendments to articles of incorporation"),
    "5.04": (
        "employee_benefit_plan",
        "Temporary suspension of trading under employee benefit plans",
    ),
    "5.05": ("amendment_code_ethics", "Amendments to the registrant's code of ethics"),
    "5.06": ("shell_company", "Change in shell company status"),
    "5.07": ("shareholder_vote", "Submission of matters to shareholder vote"),
    "5.08": ("fiscal_year_change", "Shareholder director nominations"),
    "6.01": ("ats_discontinuance", "ATS discontinuance"),
    "7.01": ("regulation_fd", "Regulation FD disclosure"),
    "8.01": ("other_events", "Other events"),
    "9.01": ("financial_statements_exhibits", "Financial statements and exhibits"),
}

_ITEM_RE = re.compile(r"Item\s+(\d+\.\d+)", re.IGNORECASE)


def classify_8k(text: str) -> list[tuple[str, str]]:
    """Extract (event_type_id, label) pairs from 8-K text, ordered by appearance."""
    seen: set[str] = set()
    results: list[tuple[str, str]] = []
    for m in _ITEM_RE.finditer(text):
        item_num = m.group(1)
        if item_num in seen:
            continue
        seen.add(item_num)
        mapping = _ITEMS.get(item_num)
        if mapping:
            results.append(mapping)
    return results


def primary_event_type(text: str) -> tuple[str, str] | None:
    """Return the most significant event type (first non-9.01 Item found)."""
    for event_type, label in classify_8k(text):
        if event_type != "financial_statements_exhibits":
            return event_type, label
    return None
