# SPDX-License-Identifier: AGPL-3.0-or-later
"""Options chain routes (OP-30..39): expirations, chain, IV surface, implied move."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import OptionContract, OptionsRequest
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError

router = APIRouter(prefix="/api/v1/options", tags=["options"])

_CHAIN_CAPS = [Capability.OPTIONS_CHAIN, Capability.OPTIONS_GREEKS]


class ContractOut(BaseModel):
    """OP-31 — one option contract in the response envelope."""

    symbol: str
    underlying: str
    expiration: date
    strike: float
    option_type: str
    last: float | None = None
    bid: float | None = None
    ask: float | None = None
    mid: float | None = None
    volume: int | None = None
    open_interest: int | None = None
    iv: float | None = Field(default=None, description="Annualised implied volatility.")
    delta: float | None = None
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    rho: float | None = None
    itm: bool | None = None
    fetched_at: datetime
    provider: str


class IVCell(BaseModel):
    expiration: date
    strike: float
    option_type: str
    iv: float
    dte: int = Field(description="Calendar days to expiry.")


class IVSurfaceOut(BaseModel):
    underlying: str
    spot: float | None
    cells: list[IVCell]


class ImpliedMoveOut(BaseModel):
    underlying: str
    expiry: date
    event_date: date | None = None
    straddle_mid: float
    spot: float
    implied_move_pct: float
    one_sigma_low: float
    one_sigma_high: float
    fetched_at: datetime
    provider: str


def _missing(layer: ProviderLayer) -> list[str]:
    return sorted(
        set(layer.router.missing(_CHAIN_CAPS))
        | set(layer.router.missing([Capability.OPTIONS_EXPIRATIONS]))
    )


@router.get(
    "/{symbol}/expirations",
    response_model=Envelope[list[date]],
    operation_id="getOptionsExpirations",
)
async def get_options_expirations(
    request: Request,
    symbol: str,
    as_of: Annotated[date | None, Query(description="Point-in-time date.")] = None,
) -> Envelope[list[date]]:
    """Available expiration dates for the symbol's options (OP-30)."""
    layer: ProviderLayer = request.app.state.providers
    sym = symbol.upper()
    missing = layer.router.missing([Capability.OPTIONS_EXPIRATIONS])
    if missing:
        return Envelope(data=[], meta=Meta(missing_capabilities=missing))
    req = OptionsRequest(underlying=sym, as_of=as_of)
    try:
        routed = await layer.router.call(Capability.OPTIONS_EXPIRATIONS, req)
        expirations: list[date] = list(routed.data)
    except (MissingCapabilityError, AllProvidersFailedError) as exc:
        raise HTTPException(503, str(exc)) from exc
    return Envelope(data=expirations, meta=Meta())


@router.get(
    "/{symbol}/chain",
    response_model=Envelope[list[ContractOut]],
    operation_id="getOptionsChain",
)
async def get_options_chain(
    request: Request,
    symbol: str,
    expiration: Annotated[date | None, Query(description="Filter to one expiration.")] = None,
    option_type: Annotated[str, Query(description='"call", "put", or "both".')] = "both",
    min_oi: Annotated[int, Query(ge=0, description="Minimum open interest.")] = 0,
    as_of: Annotated[date | None, Query(description="Point-in-time date.")] = None,
) -> Envelope[list[ContractOut]]:
    """Full options chain, optionally filtered to one expiration (OP-31)."""
    layer: ProviderLayer = request.app.state.providers
    sym = symbol.upper()
    if option_type not in ("call", "put", "both"):
        raise HTTPException(422, 'option_type must be "call", "put", or "both"')
    missing = layer.router.missing(_CHAIN_CAPS)
    if len(missing) == len(_CHAIN_CAPS):
        return Envelope(data=[], meta=Meta(missing_capabilities=missing))
    cap = (
        Capability.OPTIONS_GREEKS
        if Capability.OPTIONS_GREEKS not in missing
        else Capability.OPTIONS_CHAIN
    )
    req = OptionsRequest(
        underlying=sym,
        as_of=as_of,
        expiration=expiration,
        option_type=option_type,  # type: ignore[arg-type]
        min_oi=min_oi,
    )
    try:
        routed = await layer.router.call(cap, req)
        contracts: list[OptionContract] = list(routed.data)
    except (MissingCapabilityError, AllProvidersFailedError) as exc:
        raise HTTPException(503, str(exc)) from exc
    out = [ContractOut.model_validate(c.model_dump()) for c in contracts]
    provider = contracts[0].provider if contracts else None
    fetched = max((c.fetched_at for c in contracts), default=None)
    return Envelope(
        data=out,
        meta=Meta(provider=provider, fetched_at=fetched, missing_capabilities=missing),
    )


@router.get(
    "/{symbol}/iv-surface",
    response_model=Envelope[IVSurfaceOut],
    operation_id="getIVSurface",
)
async def get_iv_surface(
    request: Request,
    symbol: str,
    as_of: Annotated[date | None, Query()] = None,
) -> Envelope[IVSurfaceOut]:
    """IV for every (expiry, strike) cell across all expirations (OP-25)."""
    layer: ProviderLayer = request.app.state.providers
    sym = symbol.upper()
    missing = layer.router.missing(_CHAIN_CAPS)
    if len(missing) == len(_CHAIN_CAPS):
        return Envelope(
            data=IVSurfaceOut(underlying=sym, spot=None, cells=[]),
            meta=Meta(missing_capabilities=missing),
        )
    cap = (
        Capability.OPTIONS_GREEKS
        if Capability.OPTIONS_GREEKS not in missing
        else Capability.OPTIONS_CHAIN
    )
    req = OptionsRequest(underlying=sym, as_of=as_of, option_type="both")
    try:
        routed = await layer.router.call(cap, req)
        contracts: list[OptionContract] = list(routed.data)
    except (MissingCapabilityError, AllProvidersFailedError) as exc:
        raise HTTPException(503, str(exc)) from exc

    today = as_of or datetime.now(UTC).date()
    spot: float | None = None
    cells: list[IVCell] = []
    for c in contracts:
        if c.iv is None or not math.isfinite(c.iv):
            continue
        dte = (c.expiration - today).days
        cells.append(
            IVCell(
                expiration=c.expiration,
                strike=c.strike,
                option_type=c.option_type,
                iv=c.iv,
                dte=max(dte, 0),
            )
        )
    # Approximate spot from ATM: strike where |delta| is closest to 0.5
    calls = [c for c in contracts if c.option_type == "call" and c.delta is not None]
    if calls:
        atm = min(calls, key=lambda c: abs((c.delta or 0) - 0.5))
        spot = atm.strike

    provider = contracts[0].provider if contracts else None
    fetched = max((c.fetched_at for c in contracts), default=None)
    return Envelope(
        data=IVSurfaceOut(underlying=sym, spot=spot, cells=cells),
        meta=Meta(provider=provider, fetched_at=fetched, missing_capabilities=missing),
    )


@router.get(
    "/{symbol}/implied-move",
    response_model=Envelope[ImpliedMoveOut | None],
    operation_id="getImpliedMove",
)
async def get_implied_move(
    request: Request,
    symbol: str,
    expiration: Annotated[
        date | None, Query(description="Expiry to use; defaults to nearest.")
    ] = None,
    as_of: Annotated[date | None, Query()] = None,
) -> Envelope[ImpliedMoveOut | None]:
    """ATM straddle implied-move estimate (OP-30, methodology OP-50)."""
    from cerno.quant.options import implied_move as _implied_move

    layer: ProviderLayer = request.app.state.providers
    sym = symbol.upper()
    missing = layer.router.missing(_CHAIN_CAPS)
    if len(missing) == len(_CHAIN_CAPS):
        return Envelope(data=None, meta=Meta(missing_capabilities=missing))
    cap = (
        Capability.OPTIONS_GREEKS
        if Capability.OPTIONS_GREEKS not in missing
        else Capability.OPTIONS_CHAIN
    )

    # Pick the nearest expiry if none specified
    target_expiry = expiration
    if target_expiry is None:
        exp_req = OptionsRequest(underlying=sym, as_of=as_of)
        try:
            exp_routed = await layer.router.call(Capability.OPTIONS_EXPIRATIONS, exp_req)
            expirations: list[date] = list(exp_routed.data)
        except (MissingCapabilityError, AllProvidersFailedError):
            expirations = []
        if expirations:
            target_expiry = expirations[0]

    req = OptionsRequest(
        underlying=sym,
        as_of=as_of,
        expiration=target_expiry,
        option_type="both",
    )
    try:
        con_routed = await layer.router.call(cap, req)
        contracts: list[OptionContract] = list(con_routed.data)
    except (MissingCapabilityError, AllProvidersFailedError) as exc:
        raise HTTPException(503, str(exc)) from exc

    if not contracts or target_expiry is None:
        return Envelope(data=None, meta=Meta())

    # Find ATM strike: closest to the ATM call delta = 0.5 (or lowest |delta-0.5|)
    calls = [c for c in contracts if c.option_type == "call" and c.bid and c.ask]
    puts = [c for c in contracts if c.option_type == "put" and c.bid and c.ask]
    if not calls or not puts:
        return Envelope(data=None, meta=Meta())

    if any(c.delta is not None for c in calls):
        atm_call = min(calls, key=lambda c: abs((c.delta or 0) - 0.5))
    else:
        atm_call = min(calls, key=lambda c: c.strike)
    atm_put = min(puts, key=lambda c: abs(c.strike - atm_call.strike))

    result = _implied_move(
        spot=atm_call.strike,
        atm_call_bid=atm_call.bid or 0,
        atm_call_ask=atm_call.ask or 0,
        atm_put_bid=atm_put.bid or 0,
        atm_put_ask=atm_put.ask or 0,
    )
    if result is None:
        return Envelope(data=None, meta=Meta())

    provider = contracts[0].provider
    fetched = contracts[0].fetched_at
    out = ImpliedMoveOut(
        underlying=sym,
        expiry=target_expiry,
        straddle_mid=result.straddle_mid,
        spot=result.spot,
        implied_move_pct=result.implied_move_pct,
        one_sigma_low=result.one_sigma_low,
        one_sigma_high=result.one_sigma_high,
        fetched_at=fetched,
        provider=provider,
    )
    return Envelope(data=out, meta=Meta(provider=provider, fetched_at=fetched))
