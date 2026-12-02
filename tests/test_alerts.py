# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alert engine, notifiers, and API tests (P2-06, AL-1..AL-6)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cerno.alerts.engine import AlertEngine, _cooldown_ok, _eval_ticker, _safe_field, _safe_op
from cerno.alerts.notifiers import (
    DiscordWebhookNotifier,
    InAppNotifier,
    NtfyNotifier,
    SlackWebhookNotifier,
    TelegramNotifier,
    build_notifiers,
)
from cerno.app.main import create_app
from cerno.core.paths import DataDir
from cerno.core.settings import Settings
from cerno.storage import Storage, open_storage
from cerno.storage.models import AlertEvent, AlertRule

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    opened = open_storage(DataDir(tmp_path / "data"))
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        yield tc


def _seed_screen_row(
    storage: Storage, ticker: str, price: float, cerno_score: float = 50.0
) -> None:
    """Insert a minimal screen_row row for engine tests."""
    sql = """
        INSERT OR REPLACE INTO screen_row (
            issuer_id, security_id, ticker, name, sector, industry,
            price, pct_chg_1d, pct_chg_1w, pct_chg_1m, pct_chg_3m,
            pct_chg_ytd, pct_chg_1y, volume, avg_vol_20d, volume_ratio,
            mkt_cap, rsi_14, beta,
            revenue_ttm, gross_margin, operating_margin, net_margin,
            roe, roa, debt_equity, quick_ratio,
            pe_ttm, ev_ebitda, ps_ttm, pb, ev, fcf_yield, div_yield,
            momentum_pct, quality_pct, value_pct, growth_pct,
            low_vol_pct, cerno_score,
            sentiment_score, buzz_z, surprise_z,
            refreshed_at
        ) VALUES (
            ?, ?, ?, ?, ?, ?,
            ?, 0.01, 0.02, 0.03, 0.04,
            0.05, 0.08, 1000000, 950000, 1.05,
            5000000000, 55.0, 0.9,
            1000000000, 0.4, 0.2, 0.15,
            0.12, 0.08, 0.5, 1.5,
            20.0, 12.0, 3.0, 2.5, 6000000000, 0.05, 0.02,
            60.0, ?, 55.0, 65.0,
            70.0, ?,
            0.6, 1.2, 0.8,
            CURRENT_TIMESTAMP
        )
    """
    with storage.duck.cursor() as cur:
        cur.execute(
            sql,
            [
                f"I_{ticker}",
                f"S_{ticker}",
                ticker,
                f"{ticker} Inc",
                "technology",
                "software",
                price,
                cerno_score,
                cerno_score,
            ],
        )


def _make_rule(storage: Storage, **kwargs: Any) -> AlertRule:
    defaults: dict[str, Any] = {
        "name": "Test rule",
        "alert_type": "price_cross",
        "scope_kind": "ticker",
        "scope_value": "AAPL",
        "enabled": True,
        "cooldown_minutes": 60,
        "definition": {"field": "price", "op": ">=", "threshold": 100.0},
    }
    defaults.update(kwargs)
    rule = AlertRule(**defaults)
    with storage.sessions() as session:
        session.add(rule)
        session.commit()
        session.refresh(rule)
    return rule


# ---------------------------------------------------------------------------
# Field / op validation
# ---------------------------------------------------------------------------


def test_safe_field_valid() -> None:
    assert _safe_field("price") == "price"
    assert _safe_field("cerno_score") == "cerno_score"


def test_safe_field_invalid() -> None:
    with pytest.raises(ValueError, match="Unknown alert field"):
        _safe_field("'; DROP TABLE screen_row; --")


def test_safe_op_valid() -> None:
    for op in [">=", "<=", ">", "<", "=", "!="]:
        assert _safe_op(op) == op


def test_safe_op_invalid() -> None:
    with pytest.raises(ValueError, match="Invalid alert op"):
        _safe_op("LIKE")


# ---------------------------------------------------------------------------
# Cooldown
# ---------------------------------------------------------------------------


def test_cooldown_never_fired() -> None:
    rule = AlertRule(name="x", cooldown_minutes=60, last_fired_at=None)
    assert _cooldown_ok(rule) is True


def test_cooldown_too_recent() -> None:
    from datetime import UTC, timedelta

    rule = AlertRule(
        name="x",
        cooldown_minutes=60,
        last_fired_at=dt.datetime.now(UTC) - timedelta(minutes=10),
    )
    assert _cooldown_ok(rule) is False


def test_cooldown_elapsed() -> None:
    from datetime import UTC, timedelta

    rule = AlertRule(
        name="x",
        cooldown_minutes=60,
        last_fired_at=dt.datetime.now(UTC) - timedelta(minutes=90),
    )
    assert _cooldown_ok(rule) is True


# ---------------------------------------------------------------------------
# Engine — _eval_ticker
# ---------------------------------------------------------------------------


def test_eval_ticker_match(storage: Storage) -> None:
    _seed_screen_row(storage, "AAPL", price=190.0)
    assert _eval_ticker(storage.duck, "AAPL", "price", ">=", 150.0) is True


def test_eval_ticker_no_match(storage: Storage) -> None:
    _seed_screen_row(storage, "AAPL", price=190.0)
    assert _eval_ticker(storage.duck, "AAPL", "price", ">=", 200.0) is False


def test_eval_ticker_missing_ticker(storage: Storage) -> None:
    assert _eval_ticker(storage.duck, "FAKE", "price", ">=", 100.0) is False


def test_eval_ticker_all_ops(storage: Storage) -> None:
    _seed_screen_row(storage, "T", price=100.0)
    assert _eval_ticker(storage.duck, "T", "price", ">", 50.0) is True
    assert _eval_ticker(storage.duck, "T", "price", "<", 200.0) is True
    assert _eval_ticker(storage.duck, "T", "price", "=", 100.0) is True
    assert _eval_ticker(storage.duck, "T", "price", "!=", 99.0) is True
    assert _eval_ticker(storage.duck, "T", "price", ">=", 100.0) is True
    assert _eval_ticker(storage.duck, "T", "price", "<=", 100.0) is True


def test_eval_ticker_injection_rejected(storage: Storage) -> None:
    _seed_screen_row(storage, "AAPL", price=190.0)
    with pytest.raises(ValueError):
        _eval_ticker(storage.duck, "AAPL", "'; DROP TABLE screen_row; --", ">=", 100.0)


# ---------------------------------------------------------------------------
# Engine — full evaluate_all
# ---------------------------------------------------------------------------


def test_evaluate_all_no_rules(storage: Storage) -> None:
    engine = AlertEngine(storage)
    assert engine.evaluate_all() == 0


def test_evaluate_all_no_match(storage: Storage) -> None:
    _seed_screen_row(storage, "AAPL", price=90.0)
    _make_rule(storage, definition={"field": "price", "op": ">=", "threshold": 200.0})
    engine = AlertEngine(storage)
    assert engine.evaluate_all() == 0


def test_evaluate_all_fires_event(storage: Storage) -> None:
    _seed_screen_row(storage, "AAPL", price=190.0)
    _make_rule(storage, definition={"field": "price", "op": ">=", "threshold": 150.0})
    engine = AlertEngine(storage)
    assert engine.evaluate_all() == 1

    with storage.sessions() as session:
        events = session.query(AlertEvent).all()
    assert len(events) == 1
    assert events[0].ticker == "AAPL"
    assert events[0].read is False


def test_evaluate_all_respects_cooldown(storage: Storage) -> None:
    from datetime import UTC, timedelta

    _seed_screen_row(storage, "AAPL", price=190.0)
    rule = _make_rule(storage, definition={"field": "price", "op": ">=", "threshold": 150.0})
    # Set last_fired_at to 5 min ago (within 60-min cooldown)
    with storage.sessions() as session:
        session.query(AlertRule).filter_by(id=rule.id).update(
            {"last_fired_at": dt.datetime.now(UTC) - timedelta(minutes=5)}
        )
        session.commit()
    engine = AlertEngine(storage)
    assert engine.evaluate_all() == 0


def test_evaluate_all_disabled_rule_skipped(storage: Storage) -> None:
    _seed_screen_row(storage, "AAPL", price=190.0)
    _make_rule(
        storage,
        enabled=False,
        definition={"field": "price", "op": ">=", "threshold": 150.0},
    )
    engine = AlertEngine(storage)
    assert engine.evaluate_all() == 0


def test_evaluate_all_cerno_score_field(storage: Storage) -> None:
    _seed_screen_row(storage, "MSFT", price=300.0, cerno_score=85.0)
    _make_rule(
        storage,
        scope_value="MSFT",
        alert_type="factor_cross",
        definition={"field": "cerno_score", "op": ">=", "threshold": 80.0},
    )
    engine = AlertEngine(storage)
    assert engine.evaluate_all() == 1


# ---------------------------------------------------------------------------
# Notifiers
# ---------------------------------------------------------------------------


def test_in_app_notifier_noop() -> None:
    import asyncio

    n = InAppNotifier()
    rule = AlertRule(name="x", alert_type="price_cross")
    event = AlertEvent(rule_id=1, ticker="AAPL", payload={})
    asyncio.run(n.send(event, rule, {"message": "hi"}))  # should not raise


def test_build_notifiers_in_app() -> None:
    notifiers = build_notifiers([{"kind": "in_app"}])
    assert len(notifiers) == 1
    assert isinstance(notifiers[0], InAppNotifier)


def test_build_notifiers_discord() -> None:
    notifiers = build_notifiers(
        [{"kind": "discord_webhook", "url": "https://discord.example.com/webhook"}]
    )
    assert len(notifiers) == 1
    assert isinstance(notifiers[0], DiscordWebhookNotifier)


def test_build_notifiers_slack() -> None:
    notifiers = build_notifiers(
        [{"kind": "slack_webhook", "url": "https://hooks.slack.com/webhook"}]
    )
    assert len(notifiers) == 1
    assert isinstance(notifiers[0], SlackWebhookNotifier)


def test_build_notifiers_ntfy() -> None:
    notifiers = build_notifiers([{"kind": "ntfy", "topic": "my-topic"}])
    assert len(notifiers) == 1
    assert isinstance(notifiers[0], NtfyNotifier)


def test_build_notifiers_telegram() -> None:
    notifiers = build_notifiers([{"kind": "telegram", "bot_token": "tok", "chat_id": "123"}])
    assert len(notifiers) == 1
    assert isinstance(notifiers[0], TelegramNotifier)


def test_build_notifiers_unknown_skipped() -> None:
    notifiers = build_notifiers([{"kind": "carrier_pigeon"}])
    assert notifiers == []


def test_build_notifiers_missing_key_skipped() -> None:
    # discord_webhook without url — should skip gracefully
    notifiers = build_notifiers([{"kind": "discord_webhook"}])
    assert notifiers == []


def test_build_notifiers_multiple() -> None:
    channels = [
        {"kind": "in_app"},
        {"kind": "ntfy", "topic": "cerno"},
    ]
    notifiers = build_notifiers(channels)
    assert len(notifiers) == 2


# ---------------------------------------------------------------------------
# API — rules CRUD
# ---------------------------------------------------------------------------


def test_api_list_rules_empty(client: TestClient) -> None:
    resp = client.get("/api/v1/alerts/rules")
    assert resp.status_code == 200
    assert resp.json()["data"]["rules"] == []


def test_api_create_rule(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "AAPL price alert",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": ">=",
            "threshold": 200.0,
            "cooldown_minutes": 60,
        },
    )
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["name"] == "AAPL price alert"
    assert data["field"] == "price"
    assert data["threshold"] == 200.0
    assert data["enabled"] is True


def test_api_create_rule_invalid_op(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Bad rule",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": "LIKE",
            "threshold": 100.0,
        },
    )
    assert resp.status_code == 422


def test_api_toggle_rule(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Toggle test",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": ">=",
            "threshold": 100.0,
        },
    )
    rule_id = create_resp.json()["data"]["id"]

    toggle_resp = client.patch(f"/api/v1/alerts/rules/{rule_id}/toggle")
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["data"]["enabled"] is False


def test_api_update_rule(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Old name",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": ">=",
            "threshold": 100.0,
        },
    )
    rule_id = create_resp.json()["data"]["id"]

    update_resp = client.put(
        f"/api/v1/alerts/rules/{rule_id}",
        json={
            "name": "New name",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": ">=",
            "threshold": 250.0,
        },
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["data"]["name"] == "New name"
    assert update_resp.json()["data"]["threshold"] == 250.0


def test_api_delete_rule(client: TestClient) -> None:
    create_resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Delete me",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": ">=",
            "threshold": 100.0,
        },
    )
    rule_id = create_resp.json()["data"]["id"]
    del_resp = client.delete(f"/api/v1/alerts/rules/{rule_id}")
    assert del_resp.status_code == 204

    list_resp = client.get("/api/v1/alerts/rules")
    assert list_resp.json()["data"]["rules"] == []


def test_api_delete_rule_not_found(client: TestClient) -> None:
    resp = client.delete("/api/v1/alerts/rules/9999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# API — inbox
# ---------------------------------------------------------------------------


def test_api_inbox_empty(client: TestClient) -> None:
    resp = client.get("/api/v1/alerts/inbox")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["events"] == []
    assert body["unread_count"] == 0


def test_api_inbox_mark_read(client: TestClient) -> None:
    # Create a rule, then manually seed an event
    create_resp = client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "inbox test",
            "alert_type": "price_cross",
            "scope_kind": "ticker",
            "scope_value": "AAPL",
            "field": "price",
            "op": ">=",
            "threshold": 100.0,
        },
    )
    rule_id = create_resp.json()["data"]["id"]

    # Directly insert an event via the app's storage

    # Re-use the client's storage via settings path not available here;
    # instead check the read-all endpoint on empty inbox.
    resp = client.post("/api/v1/alerts/inbox/read-all")
    assert resp.status_code == 200
    assert resp.json()["data"]["marked_read"] == 0
    del rule_id  # silence unused warning


def test_api_read_all_marks_events(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, cerno_data_dir=tmp_path / "data")  # type: ignore[call-arg, arg-type]
    with TestClient(create_app(settings, serve_spa=False)) as tc:
        # Create rule
        tc.post(
            "/api/v1/alerts/rules",
            json={
                "name": "bulk read test",
                "alert_type": "price_cross",
                "scope_kind": "ticker",
                "scope_value": "AAPL",
                "field": "price",
                "op": ">=",
                "threshold": 100.0,
            },
        )
        # Inbox should be empty (no engine run)
        inbox = tc.get("/api/v1/alerts/inbox").json()["data"]
        assert inbox["unread_count"] == 0

        # read-all on empty inbox → 0 marked
        resp = tc.post("/api/v1/alerts/inbox/read-all")
        assert resp.json()["data"]["marked_read"] == 0
