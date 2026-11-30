from __future__ import annotations

import httpx

from app.infrastructure.tls import tls_verify

MAX_TEXT_LIMIT = 4000
API_BASE = "https://platform-api2.max.ru"


class MaxClient:
    def __init__(self, token: str) -> None:
        self._token = token

    def send_text(self, chat_id: str, text: str) -> None:
        if not self._token:
            raise RuntimeError("MAX_BOT_TOKEN is not configured")
        remaining = text.strip()
        while remaining:
            chunk, remaining = _split(remaining, MAX_TEXT_LIMIT)
            _post_message(self._token, chat_id, chunk)


def _split(text: str, limit: int) -> tuple[str, str]:
    if len(text) <= limit:
        return text, ""
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = text.rfind(" ", 0, limit)
    if cut < limit // 2:
        cut = limit
    return text[:cut].rstrip(), text[cut:].lstrip()


def _post_message(token: str, chat_id: str, text: str) -> None:
    # chat_id may be numeric; Max accepts it as a query parameter.
    params: dict[str, int | str]
    try:
        params = {"chat_id": int(chat_id)}
    except ValueError:
        params = {"chat_id": chat_id}
    response = httpx.post(
        f"{API_BASE}/messages",
        params=params,
        headers={"Authorization": token, "Content-Type": "application/json"},
        json={"text": text, "format": "markdown"},
        timeout=20.0,
        verify=tls_verify(),
    )
    response.raise_for_status()
