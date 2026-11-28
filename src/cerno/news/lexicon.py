# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lexicon-tier financial sentiment scorer (NS-2).

Uses an original curated wordlist — not derived from any copyrighted
financial wordlist (Loughran-McDonald etc.). Words are unambiguously
positive or negative in a finance/equity context.

Returns a float in [-1, 1]: positive means bullish signal, negative bearish.
"""

from __future__ import annotations

import re

# fmt: off
_POSITIVE: frozenset[str] = frozenset({
    # Earnings / performance
    "beat", "beats", "topped", "exceeded", "surpassed", "outperformed",
    "record", "records", "best", "strongest",
    # Growth
    "grow", "grows", "grew", "growth", "expand", "expands", "expansion", "expanding",
    "accelerate", "acceleration", "momentum",
    # Price / rating actions (positive)
    "upgrade", "upgrades", "upgraded", "outperform", "overweight", "buy",
    "raise", "raises", "raised", "increase", "increases", "increased",
    "boost", "boosts", "boosted",
    # Market movement
    "surge", "surges", "surged", "rally", "rallied", "gains", "gained",
    "advance", "advances", "advanced", "rise", "rises", "rose",
    # Financial health
    "profit", "profits", "profitable", "income", "revenue",
    "margin", "margins", "cash", "dividend", "dividends",
    # Sentiment words
    "strong", "strength", "positive", "bullish", "optimistic",
    "confidence", "confident",
    # Deals / events (positive)
    "win", "wins", "won", "contract", "partnership", "deal",
    "approval", "approved", "cleared",
})

_NEGATIVE: frozenset[str] = frozenset({
    # Earnings / performance
    "miss", "misses", "missed", "below", "fell", "shortfall",
    "disappoint", "disappoints", "disappointed",
    # Decline
    "decline", "declines", "declined", "fall", "falls", "drop", "drops", "dropped",
    "decrease", "decreases", "decreased", "slowing", "slow", "slowdown",
    # Price / rating actions (negative)
    "downgrade", "downgrades", "downgraded", "underperform", "underweight", "sell",
    "cut", "cuts", "reduce", "reduces", "reduced", "lower", "lowered",
    # Market movement
    "loss", "losses", "losing", "weak", "weakness",
    # Risk / legal
    "risk", "risks", "concern", "concerns", "warning", "warnings",
    "investigation", "lawsuit", "fine", "penalty", "settlement",
    "recall", "withdrawal", "suspension",
    # Financial stress
    "debt", "impairment", "writedown", "default", "bankruptcy", "bankrupt",
    "insolvency", "dilution", "dilutive", "offering",
    # Sentiment words
    "negative", "bearish", "pessimistic",
    # Operations
    "layoff", "layoffs", "restructuring", "closure", "closing",
    "shortage", "disruption", "delay", "delays",
})
# fmt: on

_WORD_RE = re.compile(r"\b[a-z]{2,}\b")


def score(text: str) -> float:
    """Return sentiment score in [-1, 1]. 0.0 = neutral / no signal."""
    words = _WORD_RE.findall(text.lower())
    pos = sum(1 for w in words if w in _POSITIVE)
    neg = sum(1 for w in words if w in _NEGATIVE)
    total = pos + neg
    if total == 0:
        return 0.0
    return round((pos - neg) / total, 4)
