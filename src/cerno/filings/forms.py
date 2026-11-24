# SPDX-License-Identifier: AGPL-3.0-or-later
"""Form types grouped for the Filings tab's type filters (EQ-80), and point-in-time helpers."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from enum import StrEnum

from cerno.plugin_sdk.schemas import Filing


class FormGroup(StrEnum):
    ANNUAL = "annual"
    QUARTERLY = "quarterly"
    CURRENT = "current"
    PROXY = "proxy"
    INSIDER = "insider"
    OWNERSHIP = "ownership"
    REGISTRATION = "registration"
    OTHER = "other"


_EXACT: dict[str, FormGroup] = {
    **dict.fromkeys(["10-K", "10-KT", "10-K405", "20-F", "40-F"], FormGroup.ANNUAL),
    **dict.fromkeys(["10-Q", "10-QT"], FormGroup.QUARTERLY),
    **dict.fromkeys(["8-K", "6-K"], FormGroup.CURRENT),
    **dict.fromkeys(["DEF 14A", "DEFA14A", "PRE 14A", "DEFM14A", "DEF 14C"], FormGroup.PROXY),
    **dict.fromkeys(["3", "4", "5", "144"], FormGroup.INSIDER),
    **dict.fromkeys(
        ["SC 13D", "SC 13G", "SCHEDULE 13D", "SCHEDULE 13G", "13F-HR"], FormGroup.OWNERSHIP
    ),
}
_PREFIX: tuple[tuple[str, FormGroup], ...] = (
    ("S-", FormGroup.REGISTRATION),
    ("F-", FormGroup.REGISTRATION),
    ("424B", FormGroup.REGISTRATION),
)

ANNUAL_REPORTS = frozenset({"10-K", "10-K/A", "10-KT", "10-K405"})
"""Annual reports whose Item 1A (Risk Factors) the diff compares (EQ-82)."""


def base_form(form: str) -> str:
    """The form without its amendment suffix: "10-K/A" → "10-K"."""
    return form.strip().upper().removesuffix("/A")


def group(form: str) -> FormGroup:
    base = base_form(form)
    if base in _EXACT:
        return _EXACT[base]
    for prefix, g in _PREFIX:
        if base.startswith(prefix):
            return g
    return FormGroup.OTHER


def known(filings: Iterable[Filing], cutoff: datetime) -> list[Filing]:
    """Filings public at `cutoff` (accepted at or before it), newest first."""
    return sorted(
        (f for f in filings if f.filed_at <= cutoff),
        key=lambda f: (f.filed_at, f.accession),
        reverse=True,
    )


def prior_annual(filings: Sequence[Filing], current: Filing) -> Filing | None:
    """The latest original 10-K accepted before `current` (amendments rarely restate Item 1A)."""
    earlier = [
        f
        for f in filings
        if f.form in ANNUAL_REPORTS
        and not f.form.endswith("/A")
        and f.filed_at < current.filed_at
        and f.accession != current.accession
    ]
    return max(earlier, key=lambda f: (f.filed_at, f.accession), default=None)
