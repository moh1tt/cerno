# SPDX-License-Identifier: AGPL-3.0-or-later
"""Risk-factor changes between two annual reports (EQ-82), sentence by sentence.

Sentences match after normalising case, quotes, punctuation and spacing. Unmatched sentences
that are at least `EDIT_SIMILARITY` alike (difflib ratio) pair up as *edited*, so a changed
year or figure is one edit rather than one addition plus one removal. The rest are added
(only in the current report) or removed (only in the prior one)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

EDIT_SIMILARITY = 0.8
MAX_PAIRS = 400_000
"""Above this many unmatched pairs, skip edit pairing (everything is added/removed)."""
MIN_CHARS = 12
"""Shorter fragments (page numbers, lone headings words) never count as changes."""

_SENTENCE = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"\u201d\u2019)]))\s+(?=[A-Z0-9\"\u201c(])")
_NOISE = re.compile(r"[^a-z0-9]+")

Status = Literal["same", "added", "edited"]


@dataclass(frozen=True, slots=True)
class Sentence:
    text: str
    status: Status
    prior: str | None = None
    """The prior report's wording, for edited sentences."""


@dataclass(frozen=True, slots=True)
class RiskDiff:
    paragraphs: list[list[Sentence]]
    removed: list[str]

    @property
    def added(self) -> int:
        return self._count("added")

    @property
    def edited(self) -> int:
        return self._count("edited")

    @property
    def unchanged(self) -> int:
        return self._count("same")

    def _count(self, status: Status) -> int:
        return sum(s.status == status for p in self.paragraphs for s in p)


def sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(paragraph.strip()) if s.strip()]


def normalize(sentence: str) -> str:
    return _NOISE.sub(" ", sentence.lower()).strip()


def _paragraphs(text: str) -> list[list[str]]:
    return [ss for line in text.split("\n") if (ss := sentences(line))]


def _pair_edits(added: list[str], removed: list[str]) -> dict[int, int]:
    """Greedy best-first pairing of unmatched current → prior sentences by similarity."""
    if not added or not removed or len(added) * len(removed) > MAX_PAIRS:
        return {}
    candidates: list[tuple[float, int, int]] = []
    for i, a in enumerate(added):
        m = SequenceMatcher(None, "", a, autojunk=False)  # seq2 is the cached side
        for j, r in enumerate(removed):
            m.set_seq1(r)
            if (
                m.real_quick_ratio() >= EDIT_SIMILARITY
                and m.quick_ratio() >= EDIT_SIMILARITY
                and (score := m.ratio()) >= EDIT_SIMILARITY
            ):
                candidates.append((score, i, j))
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for _, i, j in sorted(candidates, reverse=True):
        if i not in pairs and j not in used:
            pairs[i] = j
            used.add(j)
    return pairs


def risk_diff(current: str, prior: str) -> RiskDiff:
    cur = _paragraphs(current)
    old = [s for p in _paragraphs(prior) for s in p]
    pool: defaultdict[str, list[int]] = defaultdict(list)
    for j, s in enumerate(old):
        pool[normalize(s)].append(j)
    matched_old: set[int] = set()
    status: dict[tuple[int, int], Status] = {}
    unmatched: list[tuple[int, int]] = []
    for p, para in enumerate(cur):
        for k, s in enumerate(para):
            key = normalize(s)
            if len(key) < MIN_CHARS:
                status[p, k] = "same"
            elif pool.get(key):
                matched_old.add(pool[key].pop(0))
                status[p, k] = "same"
            else:
                unmatched.append((p, k))
    left = [j for j, s in enumerate(old) if j not in matched_old and len(normalize(s)) >= MIN_CHARS]
    edits = _pair_edits(
        [normalize(cur[p][k]) for p, k in unmatched], [normalize(old[j]) for j in left]
    )
    prior_of: dict[tuple[int, int], str] = {}
    for i, (p, k) in enumerate(unmatched):
        if i in edits:
            status[p, k] = "edited"
            prior_of[p, k] = old[left[edits[i]]]
        else:
            status[p, k] = "added"
    paired = {left[j] for j in edits.values()}
    return RiskDiff(
        paragraphs=[
            [Sentence(s, status[p, k], prior_of.get((p, k))) for k, s in enumerate(para)]
            for p, para in enumerate(cur)
        ],
        removed=[old[j] for j in left if j not in paired],
    )
