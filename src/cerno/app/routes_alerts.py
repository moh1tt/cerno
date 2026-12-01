# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alert rules and inbox endpoints (P2-06, AL-1..AL-6)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from cerno.app.schemas import Envelope, Meta
from cerno.storage import Storage
from cerno.storage.models import AlertEvent, AlertRule, Setting

router = APIRouter(prefix="/api/v1", tags=["alerts"])


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------


class ChannelConfig(BaseModel):
    kind: str
    # Optional channel-specific fields (url, host, token, etc.) stored as extra
    model_config = {"extra": "allow"}


class AlertRuleIn(BaseModel):
    name: str = Field(max_length=128)
    alert_type: str = Field(max_length=32, default="price_cross")
    scope_kind: str = Field(max_length=16, default="ticker")
    scope_value: str = Field(max_length=64, default="")
    field: str = Field(max_length=64)
    op: str = Field(max_length=4, default=">=")
    threshold: float
    cooldown_minutes: int = Field(default=60, ge=1, le=10080)
    channels: list[dict[str, Any]] = Field(default_factory=lambda: [{"kind": "in_app"}])
    enabled: bool = True


class AlertRuleOut(BaseModel):
    id: int
    name: str
    alert_type: str
    scope_kind: str
    scope_value: str
    field: str
    op: str
    threshold: float
    cooldown_minutes: int
    channels: list[dict[str, Any]]
    enabled: bool
    last_fired_at: datetime | None
    created_at: datetime


class AlertEventOut(BaseModel):
    id: int
    rule_id: int
    fired_at: datetime
    ticker: str | None
    message: str
    read: bool


class AlertsRulesOut(BaseModel):
    rules: list[AlertRuleOut]


class AlertsInboxOut(BaseModel):
    events: list[AlertEventOut]
    unread_count: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_VALID_OPS: frozenset[str] = frozenset([">=", "<=", ">", "<", "=", "!="])
_VALID_SCOPE_KINDS: frozenset[str] = frozenset(["ticker", "watchlist", "all"])


def _rule_to_out(r: AlertRule) -> AlertRuleOut:
    defn = r.definition
    return AlertRuleOut(
        id=r.id,
        name=r.name,
        alert_type=r.alert_type,
        scope_kind=r.scope_kind,
        scope_value=r.scope_value,
        field=defn.get("field", ""),
        op=defn.get("op", ">="),
        threshold=float(defn.get("threshold", 0)),
        cooldown_minutes=r.cooldown_minutes,
        channels=defn.get("channels", [{"kind": "in_app"}]),
        enabled=r.enabled,
        last_fired_at=r.last_fired_at,
        created_at=r.created_at,
    )


def _event_to_out(e: AlertEvent) -> AlertEventOut:
    return AlertEventOut(
        id=e.id,
        rule_id=e.rule_id,
        fired_at=e.fired_at,
        ticker=e.ticker,
        message=e.payload.get("message", ""),
        read=e.read,
    )


def _validate_rule_in(body: AlertRuleIn) -> None:
    if body.op not in _VALID_OPS:
        raise HTTPException(422, f"op must be one of {sorted(_VALID_OPS)}")
    if body.scope_kind not in _VALID_SCOPE_KINDS:
        raise HTTPException(422, f"scope_kind must be one of {sorted(_VALID_SCOPE_KINDS)}")


def _get_storage(request: Request) -> Storage:
    return request.app.state.storage  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# Rules CRUD
# ---------------------------------------------------------------------------


@router.get("/alerts/rules", operation_id="listAlertRules")
def list_alert_rules(request: Request) -> Envelope[AlertsRulesOut]:
    storage = _get_storage(request)
    with storage.sessions() as session:
        rules = session.query(AlertRule).order_by(AlertRule.created_at.desc()).all()
    return Envelope(data=AlertsRulesOut(rules=[_rule_to_out(r) for r in rules]), meta=Meta())


@router.post("/alerts/rules", operation_id="createAlertRule", status_code=201)
def create_alert_rule(request: Request, body: AlertRuleIn) -> Envelope[AlertRuleOut]:
    _validate_rule_in(body)
    storage = _get_storage(request)
    rule = AlertRule(
        name=body.name,
        alert_type=body.alert_type,
        scope_kind=body.scope_kind,
        scope_value=body.scope_value,
        cooldown_minutes=body.cooldown_minutes,
        enabled=body.enabled,
        created_at=datetime.now(UTC),
        definition={
            "field": body.field,
            "op": body.op,
            "threshold": body.threshold,
            "channels": body.channels,
        },
    )
    with storage.sessions() as session:
        session.add(rule)
        session.commit()
        session.refresh(rule)
    return Envelope(data=_rule_to_out(rule), meta=Meta())


@router.put("/alerts/rules/{rule_id}", operation_id="updateAlertRule")
def update_alert_rule(request: Request, rule_id: int, body: AlertRuleIn) -> Envelope[AlertRuleOut]:
    _validate_rule_in(body)
    storage = _get_storage(request)
    with storage.sessions() as session:
        rule = session.get(AlertRule, rule_id)
        if rule is None:
            raise HTTPException(404, "Alert rule not found")
        rule.name = body.name
        rule.alert_type = body.alert_type
        rule.scope_kind = body.scope_kind
        rule.scope_value = body.scope_value
        rule.cooldown_minutes = body.cooldown_minutes
        rule.enabled = body.enabled
        rule.definition = {
            "field": body.field,
            "op": body.op,
            "threshold": body.threshold,
            "channels": body.channels,
        }
        session.commit()
        session.refresh(rule)
    return Envelope(data=_rule_to_out(rule), meta=Meta())


@router.patch("/alerts/rules/{rule_id}/toggle", operation_id="toggleAlertRule")
def toggle_alert_rule(request: Request, rule_id: int) -> Envelope[AlertRuleOut]:
    storage = _get_storage(request)
    with storage.sessions() as session:
        rule = session.get(AlertRule, rule_id)
        if rule is None:
            raise HTTPException(404, "Alert rule not found")
        rule.enabled = not rule.enabled
        session.commit()
        session.refresh(rule)
    return Envelope(data=_rule_to_out(rule), meta=Meta())


@router.delete("/alerts/rules/{rule_id}", operation_id="deleteAlertRule", status_code=204)
def delete_alert_rule(request: Request, rule_id: int) -> None:
    storage = _get_storage(request)
    with storage.sessions() as session:
        rule = session.get(AlertRule, rule_id)
        if rule is None:
            raise HTTPException(404, "Alert rule not found")
        session.delete(rule)
        session.commit()


# ---------------------------------------------------------------------------
# Inbox
# ---------------------------------------------------------------------------


@router.get("/alerts/inbox", operation_id="getAlertInbox")
def get_alert_inbox(
    request: Request, limit: int = 100, unread_only: bool = False
) -> Envelope[AlertsInboxOut]:
    storage = _get_storage(request)
    with storage.sessions() as session:
        q = session.query(AlertEvent)
        if unread_only:
            q = q.filter_by(read=False)
        events = q.order_by(AlertEvent.fired_at.desc()).limit(limit).all()
        unread = session.query(AlertEvent).filter_by(read=False).count()
    return Envelope(
        data=AlertsInboxOut(events=[_event_to_out(e) for e in events], unread_count=unread),
        meta=Meta(),
    )


@router.post("/alerts/inbox/{event_id}/read", operation_id="markAlertRead")
def mark_alert_read(request: Request, event_id: int) -> Envelope[AlertEventOut]:
    storage = _get_storage(request)
    with storage.sessions() as session:
        event = session.get(AlertEvent, event_id)
        if event is None:
            raise HTTPException(404, "Alert event not found")
        event.read = True
        session.commit()
        session.refresh(event)
    return Envelope(data=_event_to_out(event), meta=Meta())


@router.post("/alerts/inbox/read-all", operation_id="markAllAlertsRead")
def mark_all_alerts_read(request: Request) -> Envelope[dict[str, int]]:
    storage = _get_storage(request)
    with storage.sessions() as session:
        count: int = (
            session.query(AlertEvent).filter_by(read=False).update({"read": True})
        )
        session.commit()
    return Envelope(data={"marked_read": count}, meta=Meta())


# ---------------------------------------------------------------------------
# Notification channel defaults (AL-3)
# ---------------------------------------------------------------------------

_CHANNELS_KEY = "notification.channels"


class ChannelsBody(BaseModel):
    channels: list[ChannelConfig]


class TestResult(BaseModel):
    ok: bool
    message: str


@router.get("/notifications/channels", operation_id="getNotificationChannels")
def get_notification_channels(request: Request) -> Envelope[ChannelsBody]:
    storage = _get_storage(request)
    with storage.sessions() as session:
        row = session.get(Setting, _CHANNELS_KEY)
        raw = row.value.get("channels", [{"kind": "in_app"}]) if row else [{"kind": "in_app"}]
    return Envelope(data=ChannelsBody(channels=[ChannelConfig(**c) for c in raw]), meta=Meta())


@router.put("/notifications/channels", operation_id="updateNotificationChannels")
def update_notification_channels(request: Request, body: ChannelsBody) -> Envelope[ChannelsBody]:
    storage = _get_storage(request)
    channels_data = [c.model_dump() for c in body.channels]
    with storage.sessions() as session:
        row = session.get(Setting, _CHANNELS_KEY)
        if row:
            row.value = {"channels": channels_data}
        else:
            session.add(Setting(key=_CHANNELS_KEY, value={"channels": channels_data}))
        session.commit()
    return Envelope(data=body, meta=Meta())


@router.post("/notifications/channels/test", operation_id="testNotificationChannel")
async def test_notification_channel(request: Request, body: ChannelConfig) -> Envelope[TestResult]:
    from cerno.alerts.notifiers import test_channel

    try:
        await test_channel(body.model_dump())
        return Envelope(data=TestResult(ok=True, message="Test notification sent successfully."), meta=Meta())
    except Exception as exc:
        return Envelope(data=TestResult(ok=False, message=str(exc)), meta=Meta())
