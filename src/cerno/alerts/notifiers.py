# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifier plugins for alert delivery (P2-06, AL-3).

Each channel kind is a small plugin class. Credentials live in the channel
config JSON, never in environment or logs. Users supply their own endpoints.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from abc import ABC, abstractmethod
from email.mime.text import MIMEText
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from cerno.storage.models import AlertEvent, AlertRule

log = logging.getLogger(__name__)


class NotifierPlugin(ABC):
    @abstractmethod
    async def send(
        self,
        event: AlertEvent,
        rule: AlertRule,
        payload: dict[str, Any],
    ) -> None: ...


class InAppNotifier(NotifierPlugin):
    """In-app: the AlertEvent row is already in the DB inbox — nothing extra to send."""

    async def send(self, event: AlertEvent, rule: AlertRule, payload: dict[str, Any]) -> None:
        pass  # row already written by engine


class DiscordWebhookNotifier(NotifierPlugin):
    def __init__(self, url: str) -> None:
        self._url = url

    async def send(self, event: AlertEvent, rule: AlertRule, payload: dict[str, Any]) -> None:
        message = payload.get("message", rule.name)
        body = {
            "embeds": [
                {
                    "title": f"Cerno Alert: {rule.name}",
                    "description": message,
                    "color": 0x4F81BD,
                    "footer": {"text": f"Alert ID {event.id}"},
                }
            ]
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(self._url, json=body)
            resp.raise_for_status()


class SlackWebhookNotifier(NotifierPlugin):
    def __init__(self, url: str) -> None:
        self._url = url

    async def send(self, event: AlertEvent, rule: AlertRule, payload: dict[str, Any]) -> None:
        message = payload.get("message", rule.name)
        body = {
            "blocks": [
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"*Cerno Alert:* {rule.name}\n{message}"},
                }
            ]
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(self._url, json=body)
            resp.raise_for_status()


class SMTPNotifier(NotifierPlugin):
    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        from_addr: str,
        to_addr: str,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from = from_addr
        self._to = to_addr

    async def send(self, event: AlertEvent, rule: AlertRule, payload: dict[str, Any]) -> None:
        message = payload.get("message", rule.name)
        msg = MIMEText(message)
        msg["Subject"] = f"Cerno Alert: {rule.name}"
        msg["From"] = self._from
        msg["To"] = self._to
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(self._host, self._port, context=ctx) as smtp:
            smtp.login(self._username, self._password)
            smtp.sendmail(self._from, [self._to], msg.as_string())


class TelegramNotifier(NotifierPlugin):
    def __init__(self, bot_token: str, chat_id: str) -> None:
        self._token = bot_token
        self._chat_id = chat_id

    async def send(self, event: AlertEvent, rule: AlertRule, payload: dict[str, Any]) -> None:
        message = payload.get("message", rule.name)
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        body = {
            "chat_id": self._chat_id,
            "text": f"*Cerno Alert*: {rule.name}\n{message}",
            "parse_mode": "Markdown",
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json=body)
            resp.raise_for_status()


class NtfyNotifier(NotifierPlugin):
    def __init__(self, topic: str, server: str = "https://ntfy.sh") -> None:
        self._topic = topic
        self._server = server.rstrip("/")

    async def send(self, event: AlertEvent, rule: AlertRule, payload: dict[str, Any]) -> None:
        message = payload.get("message", rule.name)
        url = f"{self._server}/{self._topic}"
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                url,
                content=message.encode(),
                headers={
                    "Title": f"Cerno: {rule.name}",
                    "Priority": "default",
                    "Tags": "bell",
                },
            )
            resp.raise_for_status()


async def test_channel(channel: dict[str, Any]) -> None:
    """Send a test notification via the given channel config. Raises on failure."""
    from types import SimpleNamespace

    mock_rule = SimpleNamespace(name="Cerno Test", id=0)
    mock_event = SimpleNamespace(id=0)
    plugins = build_notifiers([channel])
    if not plugins:
        raise ValueError(f"Unknown channel kind: {channel.get('kind')!r}")
    for plugin in plugins:
        await plugin.send(
            mock_event,  # type: ignore[arg-type]
            mock_rule,  # type: ignore[arg-type]
            {"message": "🔔 Cerno test notification — it's working!"},
        )


def build_notifiers(channels: list[dict[str, Any]]) -> list[NotifierPlugin]:
    """Instantiate notifier plugins from a channel-config list."""
    result: list[NotifierPlugin] = []
    for ch in channels:
        kind = ch.get("kind", "")
        try:
            if kind == "in_app":
                result.append(InAppNotifier())
            elif kind == "discord_webhook":
                result.append(DiscordWebhookNotifier(url=ch["url"]))
            elif kind == "slack_webhook":
                result.append(SlackWebhookNotifier(url=ch["url"]))
            elif kind == "smtp":
                result.append(
                    SMTPNotifier(
                        host=ch["host"],
                        port=int(ch.get("port", 465)),
                        username=ch["username"],
                        password=ch["password"],
                        from_addr=ch["from"],
                        to_addr=ch["to"],
                    )
                )
            elif kind == "telegram":
                result.append(TelegramNotifier(bot_token=ch["bot_token"], chat_id=ch["chat_id"]))
            elif kind == "ntfy":
                result.append(
                    NtfyNotifier(topic=ch["topic"], server=ch.get("server", "https://ntfy.sh"))
                )
            else:
                log.warning("Unknown notifier kind: %r", kind)
        except (KeyError, ValueError):
            log.exception("Failed to build notifier for channel %r", ch)
    return result
