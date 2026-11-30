from __future__ import annotations

import logging
from collections.abc import Sequence

import httpx

from app.infrastructure.tls import tls_verify

logger = logging.getLogger(__name__)

CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"
MODEL = "GigaChat/GigaChat-4-708B-A41"
_EMPTY_RETRIES = 2


class GigaChatClient:
    def __init__(self, credentials: str) -> None:
        self._credentials = credentials.strip()

    def complete(self, messages: Sequence[dict[str, str]]) -> str:
        if not self._credentials:
            raise RuntimeError("GIGACHAT_CREDENTIALS is not configured")
        payload = {
            "model": MODEL,
            "messages": [
                {"role": _role(item.get("role", "user")), "content": item.get("text", "")}
                for item in messages
            ],
            "max_tokens": 2500,
            "temperature": 0.5,
            "presence_penalty": 0,
            "top_p": 0.95,
            "provider": {"sort": "price"},
        }
        attempts = 1 + _EMPTY_RETRIES
        last_text = ""
        for attempt in range(1, attempts + 1):
            response = httpx.post(
                CHAT_URL,
                headers={
                    "Authorization": f"Bearer {self._credentials}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=90.0,
                verify=tls_verify(),
            )
            response.raise_for_status()
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                logger.warning("GigaChat returned no choices attempt=%s", attempt)
                last_text = ""
            else:
                choice = choices[0]
                message = choice.get("message") or {}
                content = message.get("content") or ""
                last_text = str(content).strip()
                if last_text:
                    return last_text
                logger.warning(
                    "GigaChat returned empty content finish_reason=%s attempt=%s usage=%s",
                    choice.get("finish_reason"),
                    attempt,
                    data.get("usage"),
                )
        return last_text


def _role(role: str) -> str:
    if role == "assistant":
        return "assistant"
    if role == "system":
        return "system"
    return "user"
