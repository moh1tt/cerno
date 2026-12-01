# SPDX-License-Identifier: AGPL-3.0-or-later
"""Response envelope shared by every endpoint (MD-8)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class Meta(BaseModel):
    provider: str | None = Field(default=None, description="Provider that served the data.")
    fetched_at: datetime | None = Field(default=None, description="When the data was fetched.")
    delayed: bool = Field(default=False, description="True when data is not real-time.")
    missing_capabilities: list[str] = Field(
        default_factory=list,
        description="Capabilities the feature needs that no configured provider offers.",
    )


class Envelope[T](BaseModel):
    data: T
    meta: Meta = Field(default_factory=Meta)


class StorageStatus(BaseModel):
    sqlite: bool
    duckdb: bool


class Health(BaseModel):
    status: str = Field(description='"ok" when all checks pass, otherwise "degraded".')
    version: str
    mode: str = Field(description='"demo" when no provider keys are configured, else "live".')
    storage: StorageStatus
    configured_providers: list[str]
    demo: bool = Field(
        default=False,
        description="True when CERNO_DEMO=true (hosted public read-only demo).",
    )
