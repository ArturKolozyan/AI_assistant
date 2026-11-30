from __future__ import annotations

import logging
from collections.abc import Sequence

import httpx

from app.infrastructure.tls import tls_verify

logger = logging.getLogger(__name__)

MAX_TEXT_LIMIT = 4000
API_BASE = "https://platform-api2.max.ru"


class MaxClient:
    def __init__(self, token: str) -> None:
        self._token = token

    def send_text(
        self,
        chat_id: str,
        text: str,
        buttons: Sequence[str] | None = None,
    ) -> None:
        if not self._token:
            raise RuntimeError("MAX_BOT_TOKEN is not configured")
        remaining = text.strip()
        labels = [item.strip()[:128] for item in (buttons or []) if item.strip()][:3]
        while remaining:
            chunk, remaining = _split(remaining, MAX_TEXT_LIMIT)
            _post_message(self._token, chat_id, chunk, None if remaining else labels)

    def send_action(self, chat_id: str, action: str) -> None:
        if not self._token:
            raise RuntimeError("MAX_BOT_TOKEN is not configured")
        try:
            chat = int(chat_id)
        except ValueError:
            logger.warning("cannot send Max action, chat_id is not numeric")
            return
        try:
            response = httpx.post(
                f"{API_BASE}/chats/{chat}/actions",
                headers={"Authorization": self._token, "Content-Type": "application/json"},
                json={"action": action},
                timeout=10.0,
                verify=tls_verify(),
            )
            response.raise_for_status()
        except Exception:
            logger.warning("Max action %s failed", action, exc_info=True)


def _split(text: str, limit: int) -> tuple[str, str]:
    if len(text) <= limit:
        return text, ""
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = text.rfind(" ", 0, limit)
    if cut < limit // 2:
        cut = limit
    return text[:cut].rstrip(), text[cut:].lstrip()


def _post_message(
    token: str,
    chat_id: str,
    text: str,
    buttons: Sequence[str] | None,
) -> None:
    # chat_id may be numeric; Max accepts it as a query parameter.
    params: dict[str, int | str]
    try:
        params = {"chat_id": int(chat_id)}
    except ValueError:
        params = {"chat_id": chat_id}
    body: dict[str, object] = {"text": text, "format": "markdown"}
    if buttons:
        body["attachments"] = [
            {
                "type": "inline_keyboard",
                "payload": {
                    "buttons": [[{"type": "message", "text": label}] for label in buttons],
                },
            }
        ]
    response = httpx.post(
        f"{API_BASE}/messages",
        params=params,
        headers={"Authorization": token, "Content-Type": "application/json"},
        json=body,
        timeout=20.0,
        verify=tls_verify(),
    )
    response.raise_for_status()
