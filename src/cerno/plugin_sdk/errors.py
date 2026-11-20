# SPDX-License-Identifier: Apache-2.0
"""Errors plugins raise. The router uses the type to decide fallback and circuit-breaking."""

from __future__ import annotations


class ProviderError(Exception):
    """Transient or unknown provider failure. Router falls back and counts a failure."""


class RateLimitedError(ProviderError):
    """Provider returned 429 or equivalent. Router falls back; budget is marked exhausted."""

    def __init__(self, message: str = "rate limited", retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AuthError(ProviderError):
    """Credentials missing, invalid, or the plan lacks access. Router opens the breaker."""


class PlanRestrictedError(AuthError):
    """The key is valid but the user's plan doesn't include this data (HTTP 402/403).

    Router skips this provider for this capability only (for a day) and keeps using it
    for everything else. Subclasses `AuthError` so older handlers still treat it as auth.
    """


class NotFoundError(ProviderError):
    """The provider has no data for this request (e.g. unknown symbol).

    Router tries the next provider but does not count it as a failure.
    """
