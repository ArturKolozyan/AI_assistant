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
        self._client = httpx.Client(
            base_url=API_BASE,
            timeout=20.0,
            verify=tls_verify(),
            headers={"Authorization": token, "Content-Type": "application/json"},
        )

    def close(self) -> None:
        self._client.close()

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
            self._post_message(chat_id, chunk, None if remaining else labels)

    def send_action(self, chat_id: str, action: str) -> None:
        if not self._token:
            raise RuntimeError("MAX_BOT_TOKEN is not configured")
        try:
            chat = int(chat_id)
        except ValueError:
            logger.warning("cannot send Max action, chat_id is not numeric")
            return
        try:
            response = self._client.post(
                f"/chats/{chat}/actions",
                json={"action": action},
                timeout=10.0,
            )
            response.raise_for_status()
        except Exception:
            logger.warning("Max action %s failed", action, exc_info=True)

    def _post_message(
        self,
        chat_id: str,
        text: str,
        buttons: Sequence[str] | None,
    ) -> None:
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
        response = self._client.post("/messages", params=params, json=body)
        response.raise_for_status()


def _split(text: str, limit: int) -> tuple[str, str]:
    if len(text) <= limit:
        return text, ""
    cut = text.rfind('\n', 0, limit)
    if cut < limit // 2:
        cut = text.rfind(" ", 0, limit)
    if cut < limit // 2:
        cut = limit
    return text[:cut].rstrip(), text[cut:].lstrip()
