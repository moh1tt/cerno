# SPDX-License-Identifier: AGPL-3.0-or-later
"""First-run state for the welcome screen and setup wizard (design system §5.9).

Kept server-side so the welcome screen shows once per install, not once per browser.
The tracked tickers and starter lists picked here become watchlists in P1-08.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from cerno.app.routes_providers import require_json
from cerno.app.schemas import Envelope, Meta
from cerno.core.starter_lists import BY_ID, STARTER_LISTS
from cerno.storage.models import Setting

KEY = "onboarding"
MAX_TICKERS = 500
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-^=]{0,19}$")

Status = Literal["new", "demo", "done"]
"""new: never answered the welcome screen · demo: chose "Explore demo" · done: wizard run."""
Preset = Literal["zero", "starter", "max", "paid"]

router = APIRouter(prefix="/api/v1", tags=["onboarding"])
mutating = APIRouter(prefix="/api/v1", tags=["onboarding"], dependencies=[Depends(require_json)])


class StarterListInfo(BaseModel):
    id: str
    name: str
    description: str
    tickers: list[str]


class Onboarding(BaseModel):
    status: Status
    preset: Preset | None = None
    starter_lists: list[str] = Field(description="Ids of the starter lists the user picked.")
    tickers: list[str] = Field(description="Tickers imported by paste or CSV.")
    updated_at: datetime | None = None
    available_lists: list[StarterListInfo]


class OnboardingUpdate(BaseModel):
    status: Status | None = None
    preset: Preset | None = None
    starter_lists: list[str] | None = None
    tickers: list[str] | None = Field(default=None, max_length=MAX_TICKERS)


def _sessions(request: Request) -> sessionmaker[Session]:
    storage = getattr(request.app.state, "storage", None)
    if storage is None:
        raise HTTPException(503, "Settings storage is not available")
    sessions: sessionmaker[Session] = storage.sessions
    return sessions


def _view(value: dict[str, Any], updated_at: datetime | None) -> Envelope[Onboarding]:
    return Envelope(
        data=Onboarding(
            status=value.get("status", "new"),
            preset=value.get("preset"),
            starter_lists=[i for i in value.get("starter_lists", []) if i in BY_ID],
            tickers=list(value.get("tickers", [])),
            updated_at=updated_at.replace(tzinfo=UTC) if updated_at else None,
            available_lists=[
                StarterListInfo(
                    id=s.id, name=s.name, description=s.description, tickers=list(s.tickers)
                )
                for s in STARTER_LISTS
            ],
        ),
        meta=Meta(provider="cerno", fetched_at=datetime.now(UTC)),
    )


def _tickers(raw: list[str]) -> list[str]:
    out = list(dict.fromkeys(t.strip().upper() for t in raw if t.strip()))
    bad = [t for t in out if not TICKER_RE.match(t)]
    if bad:
        raise HTTPException(422, f"Not ticker symbols: {', '.join(bad[:5])}")
    return out


@router.get("/onboarding", response_model=Envelope[Onboarding], operation_id="getOnboarding")
async def get_onboarding(request: Request) -> Envelope[Onboarding]:
    """First-run state plus the starter lists the wizard offers."""
    with _sessions(request)() as s:
        row = s.get(Setting, KEY)
        return _view(dict(row.value) if row else {}, row.updated_at if row else None)


@mutating.put("/onboarding", response_model=Envelope[Onboarding], operation_id="updateOnboarding")
async def update_onboarding(body: OnboardingUpdate, request: Request) -> Envelope[Onboarding]:
    """Record the welcome-screen choice, preset and what to track (fields left out are kept)."""
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status", "") is None:
        del changes["status"]  # status can't be cleared, only changed
    if "starter_lists" in changes:
        ids = list(dict.fromkeys(changes["starter_lists"] or []))
        unknown = [i for i in ids if i not in BY_ID]
        if unknown:
            raise HTTPException(422, f"Unknown starter lists: {', '.join(unknown)}")
        changes["starter_lists"] = ids
    if "tickers" in changes:
        changes["tickers"] = _tickers(changes["tickers"] or [])
    with _sessions(request).begin() as s:
        row = s.get(Setting, KEY)
        value = {**(row.value if row else {}), **changes}
        if row is None:
            row = Setting(key=KEY, value=value)
            s.add(row)
        else:
            row.value = value  # reassign so SQLAlchemy sees the JSON change
        s.flush()
        return _view(value, row.updated_at)
