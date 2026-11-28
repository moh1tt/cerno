# SPDX-License-Identifier: AGPL-3.0-or-later
"""64-bit SimHash fingerprinting for near-duplicate news detection (P2-01)."""

from __future__ import annotations

import re
from hashlib import sha256

_TOKEN = re.compile(r"[a-z]{3,}")
_BITS = 64


def _hash64(token: str) -> int:
    """Deterministic 64-bit hash of a token string."""
    digest = sha256(token.encode()).digest()
    high = int.from_bytes(digest[:8], "big")
    return high & 0xFFFFFFFFFFFFFFFF


def simhash(text: str) -> int:
    """Return the 64-bit SimHash of `text` (lower-cased words ≥ 3 chars)."""
    tokens = _TOKEN.findall(text.lower())
    if not tokens:
        return 0
    counts = [0] * _BITS
    for token in tokens:
        h = _hash64(token)
        for i in range(_BITS):
            counts[i] += 1 if (h >> i) & 1 else -1
    result = 0
    for i in range(_BITS):
        if counts[i] > 0:
            result |= 1 << i
    return result


def hamming(a: int, b: int) -> int:
    """Bit population count of XOR — the number of differing bits."""
    xor = a ^ b
    xor -= (xor >> 1) & 0x5555555555555555
    xor = (xor & 0x3333333333333333) + ((xor >> 2) & 0x3333333333333333)
    xor = (xor + (xor >> 4)) & 0x0F0F0F0F0F0F0F0F
    return ((xor * 0x0101010101010101) & 0xFFFFFFFFFFFFFFFF) >> 56


DUPLICATE_THRESHOLD = 4
"""Items with Hamming distance ≤ this are considered duplicates."""
