# SPDX-License-Identifier: AGPL-3.0-or-later
"""Provider settings API (M1 §4; MD-2, MD-3, MD-5, MD-6, MD-7).

Key values are write-only: they are accepted on Test/Save but never returned. Fields set
in the environment (`.env` or env vars) are reported as `source="env"` and can't be
changed here. Mutating requests must be JSON, so a web page on another origin can't
trigger them with a simple form post (browsers preflight JSON requests).
"""

from __future__ import annotations

import asyncio
import typing
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from cerno.app.schemas import Envelope, Meta
from cerno.plugin_sdk import Capability, Health, Provider
from cerno.providers import ProviderLayer
from cerno.providers.registry import ProviderState, config_vars, load_config
from cerno.providers.router import ProviderFailure

TEST_TIMEOUT = 20.0
MAX_VALUE_LENGTH = 512


def require_json(request: Request) -> None:
    content_type = request.headers.get("content-type", "")
    if not content_type.split(";")[0].strip().lower() == "application/json":
        raise HTTPException(415, "Send JSON (Content-Type: application/json)")


router = APIRouter(prefix="/api/v1", tags=["providers"])
mutating = APIRouter(prefix="/api/v1", tags=["providers"], dependencies=[Depends(require_json)])


# --- models -------------------------------------------------------------------------------


class ConfigField(BaseModel):
    name: str
    env_var: str
    secret: bool
    required: bool
    source: Literal["env", "saved", "none"]
    value: str | None = Field(default=None, description="Current value of non-secret fields.")


class CapabilityInfo(BaseModel):
    capability: str
    quality: int
    latency: str
    notes: str = ""
    restricted: bool = Field(description="Skipped for now: the provider's plan lacks it.")


class RateLimitInfo(BaseModel):
    calls: int
    window: str = Field(description='"second", "minute", "hour", "day" or "month".')


class BudgetWindow(BaseModel):
    window: str
    limit: int
    used: int
    resets_at: datetime


class TestResult(BaseModel):
    ok: bool
    message: str
    latency_ms: float | None = None
    plan: str | None = None
    tested_at: datetime


class LastError(BaseModel):
    message: str
    outcome: str = Field(description='e.g. "auth_error", "rate_limited", "timeout".')
    at: datetime


ProviderHealth = Literal["healthy", "degraded", "rate_limited", "off"]
DEGRADED_FOR = timedelta(minutes=15)
"""A failed call marks a provider degraded for this long (unless a later test passes)."""


class ProviderInfo(BaseModel):
    id: str
    display_name: str
    homepage: str
    signup_url: str | None
    terms_url: str | None
    version: str
    author: str
    requires_key: bool
    state: ProviderState
    error: str | None = None
    enabled: bool
    fields: list[ConfigField]
    capabilities: list[CapabilityInfo]
    rate_limits: list[RateLimitInfo] = Field(description="Declared free-tier limits.")
    budget: list[BudgetWindow]
    circuit: str = Field(description='"closed" (healthy), "open" or "half_open".')
    health: ProviderHealth = Field(
        description="off: not set up or disabled · rate_limited: a budget window is spent · "
        "degraded: recent failures or circuit open · healthy: otherwise."
    )
    last_error: LastError | None = None
    last_test: TestResult | None = None


class TestRequest(BaseModel):
    values: dict[str, str] = Field(
        default_factory=dict, description="Field name → value to try; others use saved/env."
    )


class ConfigUpdate(BaseModel):
    values: dict[str, str | None] = Field(
        default_factory=dict, description="Field name → new value; null or empty removes it."
    )
    enabled: bool | None = None


class PriorityUpdate(BaseModel):
    providers: list[str] = Field(description="Provider ids in order; empty resets to default.")


# --- helpers ------------------------------------------------------------------------------


def _layer(request: Request) -> ProviderLayer:
    layer: ProviderLayer = request.app.state.providers
    return layer


def _class(layer: ProviderLayer, provider_id: str) -> type[Provider]:
    cls = layer.registry.classes.get(provider_id)
    if cls is None:
        raise HTTPException(404, f"No provider plugin named {provider_id!r} is installed")
    return cls


def _is_secret(annotation: object) -> bool:
    return annotation is SecretStr or SecretStr in typing.get_args(annotation)


def _info(layer: ProviderLayer, cls: type[Provider]) -> ProviderInfo:
    pid = cls.id
    stored = layer.store.get(pid) if layer.store else None
    env = layer.registry.environ
    fields = []
    for name, var in config_vars(cls).items():
        spec = cls.config_schema.model_fields[name]
        secret = _is_secret(spec.annotation)
        if var in env:
            source: Literal["env", "saved", "none"] = "env"
            value = env[var]
        elif stored and var in stored.values:
            source, value = "saved", stored.values[var]
        else:
            source, value = "none", None
        fields.append(
            ConfigField(name=name, env_var=var, secret=secret, required=spec.is_required(),
                        source=source, value=None if secret else value)
        )  # fmt: skip
    restricted = set(layer.router.restricted_capabilities(pid))
    status = layer.registry.statuses[pid]
    check = layer.checks.get(pid)
    failure = layer.router.last_failure.get(pid)
    budget = _budget(layer, pid)
    circuit = layer.router.breaker.state(pid).value
    return ProviderInfo(
        id=pid,
        display_name=cls.display_name,
        homepage=cls.homepage,
        signup_url=cls.signup_url,
        terms_url=cls.terms_url,
        version=cls.version,
        author=cls.author,
        requires_key=cls.requires_key,
        state=status.state,
        error=status.error,
        enabled=stored.enabled if stored else True,
        fields=fields,
        capabilities=[
            CapabilityInfo(
                capability=c.value,
                quality=s.quality,
                latency=s.latency.value,
                notes=s.notes,
                restricted=c in restricted,
            )
            for c, s in cls.capabilities.items()
        ],
        rate_limits=[RateLimitInfo(calls=r.calls, window=r.per.value) for r in cls.rate_limits],
        budget=budget,
        circuit=circuit,
        health=_health(status.state, budget, circuit, failure, check),
        last_error=(
            LastError(
                message=failure.message,
                outcome=failure.outcome.value,
                at=failure.at.replace(tzinfo=failure.at.tzinfo or UTC),
            )
            if failure
            else None
        ),
        last_test=_result(*check) if check else None,
    )


def _health(
    state: ProviderState,
    budget: list[BudgetWindow],
    circuit: str,
    failure: ProviderFailure | None,
    check: tuple[datetime, Health] | None,
) -> ProviderHealth:
    if state is not ProviderState.READY:
        return "off"
    if any(b.used >= b.limit for b in budget):
        return "rate_limited"
    if circuit != "closed":
        return "degraded"
    if failure is not None:
        at = failure.at if failure.at.tzinfo else failure.at.replace(tzinfo=UTC)
        passed_since = check is not None and check[1].ok and check[0] > at
        if datetime.now(UTC) - at < DEGRADED_FOR and not passed_since:
            return "degraded"
    return "healthy"


def _budget(layer: ProviderLayer, pid: str) -> list[BudgetWindow]:
    if pid not in layer.registry.instances:  # unconfigured: nothing is being spent
        return []
    return [
        BudgetWindow(window=u.window.value, limit=u.limit, used=u.used,
                     resets_at=u.resets_at.replace(tzinfo=UTC))
        for u in layer.router.budgets.usage(pid)
    ]  # fmt: skip


def _result(at: datetime, health: Health) -> TestResult:
    return TestResult(ok=health.ok, message=health.message, latency_ms=health.latency_ms,
                      plan=health.plan, tested_at=at)  # fmt: skip


def _env_values(
    layer: ProviderLayer, cls: type[Provider], values: dict[str, str]
) -> dict[str, str]:
    """Validate field names/lengths and map field name → env var name (trimmed values)."""
    names = config_vars(cls)
    unknown = sorted(set(values) - set(names))
    if unknown:
        raise HTTPException(422, f"{cls.display_name} has no setting named {', '.join(unknown)}")
    out = {}
    for name, value in values.items():
        if len(value) > MAX_VALUE_LENGTH:
            raise HTTPException(422, f"{name} is too long")
        out[names[name]] = value.strip()
    return out


def _envelope[T](data: T, layer: ProviderLayer) -> Envelope[T]:
    return Envelope(
        data=data,
        meta=Meta(provider="cerno", fetched_at=datetime.now(UTC),
                  missing_capabilities=layer.router.missing(list(Capability))),
    )  # fmt: skip


# --- routes -------------------------------------------------------------------------------


@router.get("/providers", response_model=Envelope[list[ProviderInfo]], operation_id="listProviders")
async def list_providers(request: Request) -> Envelope[list[ProviderInfo]]:
    """Installed providers with config state, capabilities, budgets and last test result."""
    layer = _layer(request)
    infos = [_info(layer, cls) for cls in layer.registry.classes.values()]
    return _envelope(sorted(infos, key=lambda i: (i.requires_key, i.display_name.lower())), layer)


@mutating.post(
    "/providers/{provider_id}/test", response_model=TestResult, operation_id="testProvider"
)
async def test_provider(provider_id: str, body: TestRequest, request: Request) -> TestResult:
    """Run the provider's healthcheck with the supplied values (not saved)."""
    layer = _layer(request)
    cls = _class(layer, provider_id)
    stored = layer.store.get(provider_id).values if layer.store else {}
    trial = {**stored, **layer.registry.environ, **_env_values(layer, cls, body.values)}
    config, status = load_config(cls, trial)
    now = datetime.now(UTC)
    if config is None:
        missing = ", ".join(status.missing) if status.missing else status.error
        return TestResult(ok=False, message=f"Missing or invalid: {missing}", tested_at=now)
    provider = cls(config, layer.registry.ctx)
    try:
        async with asyncio.timeout(TEST_TIMEOUT):
            health = await provider.healthcheck()
    except TimeoutError:
        health = Health(ok=False, message=f"No answer from {cls.display_name} within 20 s")
    except Exception as exc:  # a plugin bug must not surface a stack trace
        health = Health(ok=False, message=f"Test failed ({type(exc).__name__})")
    finally:
        await provider.aclose()
    layer.checks[provider_id] = (now, health)
    return _result(now, health)


@mutating.put(
    "/providers/{provider_id}/config",
    response_model=ProviderInfo,
    operation_id="updateProviderConfig",
)
async def update_config(provider_id: str, body: ConfigUpdate, request: Request) -> ProviderInfo:
    """Save keys/options (encrypted) and/or enable or disable a provider."""
    layer = _layer(request)
    cls = _class(layer, provider_id)
    if layer.store is None:
        raise HTTPException(503, "Settings storage is not available")
    values = {k: v or "" for k, v in body.values.items()}
    changes = _env_values(layer, cls, values)
    managed = sorted(set(changes) & layer.registry.env_managed(provider_id))
    if managed:
        raise HTTPException(409, f"Managed by the environment (.env): {', '.join(managed)}")
    if changes:
        merged = {**layer.store.get(provider_id).values, **changes, **layer.registry.environ}
        _, status = load_config(cls, {k: v for k, v in merged.items() if v})
        if status.state is ProviderState.INVALID_CONFIG:
            raise HTTPException(422, status.error or "Invalid configuration")
        layer.store.save_values(provider_id, {k: v or None for k, v in changes.items()})
    if body.enabled is not None:
        layer.store.set_enabled(provider_id, body.enabled)
    await layer.apply(provider_id)
    if changes:  # a new key makes the old test result meaningless
        layer.checks.pop(provider_id, None)
    return _info(layer, cls)


@mutating.delete(
    "/providers/{provider_id}/config",
    response_model=ProviderInfo,
    operation_id="clearProviderConfig",
)
async def clear_config(provider_id: str, request: Request) -> ProviderInfo:
    """Forget keys saved in the app (environment values are untouched)."""
    layer = _layer(request)
    cls = _class(layer, provider_id)
    if layer.store is None:
        raise HTTPException(503, "Settings storage is not available")
    layer.store.clear(provider_id)
    layer.checks.pop(provider_id, None)
    await layer.apply(provider_id)
    return _info(layer, cls)


@mutating.put(
    "/capabilities/{capability}/priority",
    response_model=list[str],
    operation_id="setCapabilityPriority",
)
async def set_priority(capability: str, body: PriorityUpdate, request: Request) -> list[str]:
    """Set the provider order for one capability (MD-3); returns the resulting chain."""
    layer = _layer(request)
    try:
        cap = Capability(capability)
    except ValueError:
        raise HTTPException(404, f"Unknown capability {capability!r}") from None
    if layer.store is None:
        raise HTTPException(503, "Settings storage is not available")
    order = list(dict.fromkeys(body.providers))
    unsupported = [p for p in order if cap not in getattr(layer.registry.classes.get(p),
                                                          "capabilities", {})]  # fmt: skip
    if unsupported:
        raise HTTPException(422, f"Not providers of {cap.value}: {', '.join(unsupported)}")
    layer.store.set_priority(cap, order)
    if order:
        layer.router.priorities[cap] = order
    else:
        layer.router.priorities.pop(cap, None)
    return [p.id for p in layer.router.chain(cap)]
