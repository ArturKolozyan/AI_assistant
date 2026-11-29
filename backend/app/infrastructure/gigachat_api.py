from __future__ import annotations

import time
import uuid
from collections.abc import Sequence

import httpx

from app.infrastructure.tls import tls_verify

OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT_URL = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
SCOPE = "GIGACHAT_API_PERS"


class GigaChatClient:
    def __init__(self, credentials: str) -> None:
        self._credentials = credentials
        self._token = ""
        self._token_expires_at = 0.0

    def complete(self, messages: Sequence[dict[str, str]]) -> str:
        token = self._access_token()
        payload = {
            "model": "GigaChat",
            "messages": [
                {"role": _role(item.get("role", "user")), "content": item.get("text", "")}
                for item in messages
            ],
            "temperature": 0.3,
        }
        response = httpx.post(
            CHAT_URL,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json=payload,
            timeout=45.0,
            verify=tls_verify(),
        )
        response.raise_for_status()
        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        return str(content).strip()

    def _access_token(self) -> str:
        if not self._credentials:
            raise RuntimeError("GIGACHAT_CREDENTIALS is not configured")
        now = time.time()
        if self._token and now < self._token_expires_at - 30:
            return self._token
        response = httpx.post(
            OAUTH_URL,
            headers={
                "Authorization": f"Basic {self._credentials}",
                "RqUID": str(uuid.uuid4()),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={"scope": SCOPE},
            timeout=20.0,
            verify=tls_verify(),
        )
        response.raise_for_status()
        data = response.json()
        token = str(data.get("access_token") or "")
        if not token:
            raise RuntimeError("GigaChat did not return an access token")
        expires_at = data.get("expires_at")
        if isinstance(expires_at, (int, float)) and expires_at > 10_000_000_000:
            # milliseconds
            self._token_expires_at = float(expires_at) / 1000.0
        elif isinstance(expires_at, (int, float)):
            self._token_expires_at = float(expires_at)
        else:
            self._token_expires_at = now + 25 * 60
        self._token = token
        return token


def _role(role: str) -> str:
    if role == "assistant":
        return "assistant"
    if role == "system":
        return "system"
    return "user"
