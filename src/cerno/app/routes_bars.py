# SPDX-License-Identifier: AGPL-3.0-or-later
"""Daily, weekly, monthly and intraday bars with adjustments and market cap (MD-30..33,
MD-44)."""

from __future__ import annotations

import asyncio
import contextlib
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.bars import indicators as ind
from cerno.bars.intraday import IntradayTf, read_intraday
from cerno.bars.intraday import state as minute_state
from cerno.bars.store import Timeframe, last_close, read_daily, state
from cerno.core.settings import Settings
from cerno.jobs.bars import Listing, fetch_recent
from cerno.jobs.intraday import fetch_recent as fetch_minutes
from cerno.jobs.intraday import stored_source
from cerno.market.calendar import NEW_YORK
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import Adjustment, IntradayBarsRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.securities.resolve import resolve
from cerno.storage import Storage
from cerno.storage.duck import DuckDB

router = APIRouter(prefix="/api/v1", tags=["bars"])
DEFAULT_SPAN = timedelta(days=366)


class BarPoint(BaseModel):
    t: date = Field(description="Session date (weekly/monthly: the period's first session).")
    o: float
    h: float
    l: float  # noqa: E741 - OHLC convention
    c: float
    v: float
    market_cap: float | None = Field(
        default=None, description="Raw close x shares outstanding known that day (issuer total)."
    )


class ProfileBinOut(BaseModel):
    low: float
    high: float
    volume: float
    up_volume: float = Field(description="Volume from bars that closed at or above their open.")


class IndicatorOut(BaseModel):
    id: str = Field(description="Canonical spec, defaults filled in (`bb` -> `bb:20:2`).")
    kind: ind.Kind
    params: list[float]
    lines: dict[str, list[float | None]] = Field(
        description="Line name -> one value per bar in `bars` (null during warm-up)."
    )
    profile: list[ProfileBinOut] | None = Field(
        default=None, description="Volume profile bins, lowest price first (`vp` only)."
    )


IndicatorQuery = Annotated[
    list[str],
    Query(
        alias="ind",
        description="Indicators as `kind[:param...]`: sma:20, ema:20, bb:20:2, vwap, rsi:14, "
        "macd:12:26:9, atr:14, obv, vp:24, ha (Heikin-Ashi). Repeat or comma-separate; "
        f"at most {ind.MAX_SPECS}. Values are computed with enough earlier bars to warm up.",
    ),
]


def _specs(texts: Sequence[str]) -> list[ind.Spec]:
    try:
        return ind.parse_all(texts)
    except ind.SpecError as e:
        raise HTTPException(422, str(e)) from None


def _evaluate(specs: Sequence[ind.Spec], series: ind.Series) -> list[IndicatorOut]:
    out: list[IndicatorOut] = []
    for spec in specs:
        r = ind.evaluate(spec, series)
        profile = (
            [ProfileBinOut(low=b.low, high=b.high, volume=b.volume, up_volume=b.up_volume)
             for b in r.profile]
            if r.profile is not None
            else None
        )  # fmt: skip
        out.append(
            IndicatorOut(
                id=spec.id, kind=spec.kind, params=list(spec.params), lines=r.lines,
                profile=profile,
            )
        )  # fmt: skip
    return out


def _warmup(specs: Sequence[ind.Spec]) -> int:
    return max((s.warmup for s in specs), default=0)


def _daily_lead(tf: Timeframe, bars: int) -> timedelta:
    """Calendar span holding at least `bars` earlier bars of `tf` (holidays included)."""
    if bars == 0:
        return timedelta(0)
    if tf is Timeframe.WEEK:
        return timedelta(weeks=bars + 1)
    if tf is Timeframe.MONTH:
        return timedelta(days=31 * (bars + 1))
    return timedelta(days=math.ceil(bars * 7 / 5) + 10)


class BarEvent(BaseModel):
    t: date = Field(description="Ex-date.")
    kind: Literal["split", "dividend"]
    value: float = Field(description="Split: new shares per old share; dividend: cash per share.")


class BarSeries(BaseModel):
    symbol: str
    security_id: str
    tf: Timeframe
    adjust: Adjustment
    start: date
    end: date
    bars: list[BarPoint] = Field(description="Oldest first.")
    history_from: date | None = Field(description="Oldest stored session.")
    history_complete: bool = Field(description="Backfill reached the provider's first bar.")
    adjusted_by_actions: bool = Field(
        description="Splits/dividends are known (else split/total equal raw)."
    )
    events: list[BarEvent] = Field(
        default_factory=list, description="Splits and dividends in the range (chart markers)."
    )
    indicators: list[IndicatorOut] = Field(
        default_factory=list, description="Requested indicators, aligned with `bars`."
    )


def _events(duck: DuckDB, security_id: str, start: date, end: date) -> list[BarEvent]:
    with duck.cursor() as cur:
        rows = cur.execute(
            "SELECT ex_date, kind, CASE WHEN kind = 'split' THEN ratio ELSE amount END "
            "FROM corporate_action WHERE security_id = ? AND ex_date BETWEEN ? AND ? "
            "AND kind IN ('split', 'dividend') ORDER BY ex_date",
            [security_id, start, end],
        ).fetchall()
    return [BarEvent(t=r[0], kind=r[1], value=float(r[2])) for r in rows if r[2] is not None]


async def _resolve(
    layer: ProviderLayer, duck: DuckDB, symbol: str
) -> tuple[Listing, str | None] | None:
    """The stored listing, or one a provider knows (added now: first open of a ticker)."""
    found = await resolve(layer, duck, symbol, datetime.now(UTC))
    return (Listing(found.security_id, found.ticker), found.issuer_id) if found else None


@router.get("/bars/{symbol}", response_model=Envelope[BarSeries], operation_id="getBars")
async def get_bars(
    request: Request,
    symbol: str,
    tf: Timeframe = Timeframe.DAY,
    adjust: Adjustment = Adjustment.SPLIT,
    start: Annotated[
        date | None, Query(alias="from", description="Default: one year before `to`.")
    ] = None,
    end: Annotated[date | None, Query(alias="to", description="Default: the last close.")] = None,
    indicator: IndicatorQuery = [],  # noqa: B006 - FastAPI copies query defaults
) -> Envelope[BarSeries]:
    """Price history, with indicators when asked; the missing recent range is fetched first
    (one call)."""
    specs = _specs(indicator)
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    found = await _resolve(layer, storage.duck, symbol)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    listing, issuer_id = found
    now = datetime.now(UTC)
    # Answer from what's stored when no provider can help; meta says what's missing.
    with contextlib.suppress(MissingCapabilityError, AllProvidersFailedError):
        await fetch_recent(layer, storage.duck, listing, now)
    end = end or last_close(now)
    start = start or end - DEFAULT_SPAN
    if start > end:
        raise HTTPException(422, "`from` is after `to`")
    lead = _daily_lead(tf, _warmup(specs))
    loaded = await asyncio.to_thread(
        read_daily, storage.duck, listing.security_id, issuer_id, start - lead, end, adjust, tf
    )
    first = next((i for i, r in enumerate(loaded) if r.day >= start), len(loaded))
    rows = loaded[first:]
    series = ind.Series(
        [r.open for r in loaded], [r.high for r in loaded], [r.low for r in loaded],
        [r.close for r in loaded], [r.volume for r in loaded], first,
    )  # fmt: skip
    current = await asyncio.to_thread(state, storage.duck, listing.security_id)
    needs = [Capability.BARS_DAILY]
    if adjust is not Adjustment.RAW and current.provider != "demo":  # demo has no actions
        needs.append(Capability.CORPORATE_SPLITS)
        if adjust is Adjustment.TOTAL:
            needs.append(Capability.CORPORATE_DIVIDENDS)
    return Envelope(
        data=BarSeries(
            symbol=listing.ticker, security_id=listing.security_id, tf=tf, adjust=adjust,
            start=start, end=end,
            bars=[
                BarPoint(t=r.day, o=r.open, h=r.high, l=r.low, c=r.close, v=r.volume,
                         market_cap=r.market_cap)
                for r in rows
            ],
            history_from=current.first, history_complete=current.complete,
            adjusted_by_actions=current.actions_at is not None,
            events=await asyncio.to_thread(_events, storage.duck, listing.security_id, start, end),
            indicators=_evaluate(specs, series),
        ),
        meta=Meta(
            provider=current.provider, fetched_at=current.fetched_at,
            missing_capabilities=layer.router.missing(needs),
        ),
    )  # fmt: skip


INTRADAY_SPAN = {
    IntradayTf.MIN1: timedelta(days=4),  # always reaches back over a weekend
    IntradayTf.MIN5: timedelta(days=7),
    IntradayTf.MIN15: timedelta(days=14),
    IntradayTf.HOUR: timedelta(days=30),
}


class IntradayPoint(BaseModel):
    t: datetime = Field(description="Bucket start (UTC).")
    o: float
    h: float
    l: float  # noqa: E741 - OHLC convention
    c: float
    v: float


class IntradaySeries(BaseModel):
    symbol: str
    security_id: str
    tf: IntradayTf
    adjust: Adjustment
    extended: bool
    start: datetime
    end: datetime
    bars: list[IntradayPoint] = Field(description="Oldest first.")
    stored: bool = Field(
        description="From the stored window; false for demo's simulated replay (not stored)."
    )
    window_from: datetime | None = Field(description="Oldest time the window covers.")
    indicators: list[IndicatorOut] = Field(
        default_factory=list, description="Requested indicators, aligned with `bars`."
    )


@router.get(
    "/bars/{symbol}/intraday",
    response_model=Envelope[IntradaySeries],
    operation_id="getIntradayBars",
)
async def get_intraday(
    request: Request,
    symbol: str,
    tf: IntradayTf = IntradayTf.MIN1,
    adjust: Adjustment = Adjustment.SPLIT,
    extended: Annotated[
        bool, Query(description="Include pre- and after-market minutes (04:00-20:00 ET).")
    ] = False,
    start: Annotated[
        datetime | None, Query(alias="from", description="Default: depends on `tf`.")
    ] = None,
    end: Annotated[datetime | None, Query(alias="to", description="Default: now.")] = None,
    indicator: IndicatorQuery = [],  # noqa: B006 - FastAPI copies query defaults
) -> Envelope[IntradaySeries]:
    """Intraday bars, with indicators when asked: the minutes since the last stored one are
    fetched first (one call)."""
    specs = _specs(indicator)
    storage: Storage = request.app.state.storage
    layer: ProviderLayer = request.app.state.providers
    settings: Settings = request.app.state.settings
    found = await _resolve(layer, storage.duck, symbol)
    if found is None:
        raise HTTPException(404, f"Unknown symbol {symbol.upper()}")
    listing, _ = found
    now = datetime.now(UTC)
    end = (end or now).astimezone(UTC)
    start = (start or end - INTRADAY_SPAN[tf]).astimezone(UTC)
    if start >= end:
        raise HTTPException(422, "`from` is not before `to`")
    missing = layer.router.missing([Capability.BARS_INTRADAY])
    # Earlier sessions to warm indicators up: a regular session has 390 minutes.
    warm = _warmup(specs)
    lead = timedelta(days=math.ceil(warm * tf.minutes / 390) + 4) if warm else timedelta(0)

    def envelope(
        loaded: list[IntradayPoint],
        provider: str | None,
        fetched: datetime | None,
        stored: bool,
        window_from: datetime | None,
    ) -> Envelope[IntradaySeries]:
        first = next((i for i, p in enumerate(loaded) if p.t >= start), len(loaded))
        series = ind.Series(
            [p.o for p in loaded],
            [p.h for p in loaded],
            [p.l for p in loaded],
            [p.c for p in loaded],
            [p.v for p in loaded],
            first,
            [p.t.astimezone(NEW_YORK).date() for p in loaded],
        )
        return Envelope(
            data=IntradaySeries(
                symbol=listing.ticker, security_id=listing.security_id, tf=tf, adjust=adjust,
                extended=extended, start=start, end=end, bars=loaded[first:], stored=stored,
                window_from=window_from, indicators=_evaluate(specs, series),
            ),
            meta=Meta(provider=provider, fetched_at=fetched, missing_capabilities=missing),
        )  # fmt: skip

    if not stored_source(layer):
        if missing:
            return envelope([], None, None, False, None)
        # Demo: a simulated session replayed around now; served as is, never stored.
        try:
            routed = await layer.router.call(
                Capability.BARS_INTRADAY,
                IntradayBarsRequest(symbol=listing.ticker, start=start - lead, end=end,
                                    interval_minutes=tf.minutes),
            )  # fmt: skip
        except (MissingCapabilityError, AllProvidersFailedError):
            return envelope([], None, None, False, None)
        points = [IntradayPoint(t=b.ts, o=b.open, h=b.high, l=b.low, c=b.close, v=b.volume)
                  for b in routed.data]  # fmt: skip
        return envelope(points, routed.provider, now, False, None)

    with contextlib.suppress(MissingCapabilityError, AllProvidersFailedError):
        await fetch_minutes(layer, storage.duck, listing, now, settings.cerno_intraday_days)
    rows = await asyncio.to_thread(
        read_intraday, storage.duck, listing.security_id, start - lead, end, tf, adjust,
        extended=extended,
    )  # fmt: skip
    current = await asyncio.to_thread(minute_state, storage.duck, listing.security_id)
    points = [IntradayPoint(t=r.ts, o=r.open, h=r.high, l=r.low, c=r.close, v=r.volume)
              for r in rows]  # fmt: skip
    return envelope(points, current.provider, current.fetched_at, True, current.covered_from)
