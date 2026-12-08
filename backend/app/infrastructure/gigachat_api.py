from __future__ import annotations

import logging
import time
from collections.abc import Sequence

import httpx

from app.infrastructure.tls import tls_verify

logger = logging.getLogger(__name__)

CHAT_URL = "https://foundation-models.api.cloud.ru/v1/chat/completions"
MODEL = "GigaChat/GigaChat-4-708B-A41"
_EMPTY_RETRIES = 2
_RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504})
_RETRYABLE_ERRORS = (
    httpx.ConnectError,
    httpx.TimeoutException,
    httpx.RemoteProtocolError,
)


class GigaChatClient:
    def __init__(self, credentials: str) -> None:
        self._credentials = credentials.strip()
        self._client = httpx.Client(
            timeout=45.0,
            verify=tls_verify(),
            headers={
                "Authorization": f"Bearer {self._credentials}",
                "Content-Type": "application/json",
            },
        )

    def close(self) -> None:
        self._client.close()

    def complete(self, messages: Sequence[dict[str, str]]) -> str:
        if not self._credentials:
            raise RuntimeError("GIGACHAT_CREDENTIALS is not configured")
        payload = {
            "model": MODEL,
            "messages": [
                {"role": _role(item.get("role", "user")), "content": item.get("text", "")}
                for item in messages
            ],
            "max_tokens": 500,
            "temperature": 0.5,
            "presence_penalty": 0,
            "top_p": 0.95,
            "provider": {"sort": "latency"},
        }
        attempts = 1 + _EMPTY_RETRIES
        last_text = ""
        for attempt in range(1, attempts + 1):
            try:
                response = self._client.post(CHAT_URL, json=payload)
            except _RETRYABLE_ERRORS:
                logger.warning("GigaChat transport error attempt=%s", attempt, exc_info=True)
                if attempt == attempts:
                    raise
                time.sleep(0.5 * attempt)
                continue
            if response.status_code in _RETRYABLE_STATUS:
                logger.warning(
                    "GigaChat HTTP %s attempt=%s",
                    response.status_code,
                    attempt,
                )
                if attempt == attempts:
                    response.raise_for_status()
                time.sleep(0.5 * attempt)
                continue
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
            if attempt < attempts:
                time.sleep(0.5 * attempt)
        return last_text


def _role(role: str) -> str:
    if role == "assistant":
        return "assistant"
    if role == "system":
        return "system"
    return "user"
