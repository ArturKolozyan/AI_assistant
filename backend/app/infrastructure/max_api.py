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
        images: Sequence[tuple[bytes, str]] | None = None,
    ) -> None:
        if not self._token:
            raise RuntimeError("MAX_BOT_TOKEN is not configured")
        remaining = text.strip()
        labels = [item.strip()[:128] for item in (buttons or []) if item.strip()]
        tokens: list[str] = []
        for content, content_type in images or []:
            token = self._upload_image(content, content_type)
            if token:
                tokens.append(token)
        # Max accepts at most 12 attachments in one message, including the keyboard.
        first_batch = 11 if labels else 12
        pending = list(tokens)
        first_images = pending[:first_batch]
        pending = pending[first_batch:]
        while remaining:
            chunk, remaining = _split(remaining, MAX_TEXT_LIMIT)
            last = not remaining
            self._post_message(
                chat_id,
                chunk,
                None if not last else labels,
                first_images if last else None,
            )
        while pending:
            batch = pending[:12]
            pending = pending[12:]
            self._post_message(chat_id, "", None, batch)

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

    def _upload_image(self, content: bytes, content_type: str) -> str | None:
        if not content:
            return None
        try:
            prepared = self._client.post("/uploads", params={"type": "image"})
            prepared.raise_for_status()
            upload_url = prepared.json().get("url")
            if not isinstance(upload_url, str) or not upload_url:
                return None
            filename, mime = _image_name(content_type)
            uploaded = httpx.post(
                upload_url,
                headers={"Authorization": self._token},
                files={"data": (filename, content, mime)},
                timeout=30.0,
                verify=tls_verify(),
            )
            uploaded.raise_for_status()
            return _image_token(uploaded.json())
        except Exception:
            logger.warning("Max image upload failed", exc_info=True)
            return None

    def _post_message(
        self,
        chat_id: str,
        text: str,
        buttons: Sequence[str] | None,
        image_tokens: Sequence[str] | None = None,
    ) -> None:
        params: dict[str, int | str]
        try:
            params = {"chat_id": int(chat_id)}
        except ValueError:
            params = {"chat_id": chat_id}
        body: dict[str, object] = {"text": text, "format": "markdown"}
        attachments: list[dict[str, object]] = []
        for token in image_tokens or []:
            attachments.append({"type": "image", "payload": {"token": token}})
        if buttons:
            attachments.append(
                {
                    "type": "inline_keyboard",
                    "payload": {
                        "buttons": [[{"type": "message", "text": label}] for label in buttons],
                    },
                }
            )
        if attachments:
            body["attachments"] = attachments
        response = self._client.post("/messages", params=params, json=body)
        rejected = isinstance(response.status_code, int) and response.status_code >= 400
        if rejected and image_tokens:
            logger.warning("Max rejected message with images, sending text only")
            body.pop("attachments", None)
            if buttons:
                body["attachments"] = [
                    {
                        "type": "inline_keyboard",
                        "payload": {
                            "buttons": [
                                [{"type": "message", "text": label}] for label in buttons
                            ],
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


def _image_name(content_type: str) -> tuple[str, str]:
    if content_type == "image/png":
        return "plant.png", "image/png"
    if content_type in {"image/jpeg", "image/jpg"}:
        return "plant.jpg", "image/jpeg"
    if content_type == "image/gif":
        return "plant.gif", "image/gif"
    return "plant.png", content_type or "application/octet-stream"


def _image_token(payload: object) -> str | None:
    if isinstance(payload, dict):
        token = payload.get("token")
        if isinstance(token, str) and token:
            return token
        for value in payload.values():
            found = _image_token(value)
            if found:
                return found
    if isinstance(payload, list):
        for value in payload:
            found = _image_token(value)
            if found:
                return found
    return None
