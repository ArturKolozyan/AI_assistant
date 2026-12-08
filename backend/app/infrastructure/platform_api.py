from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from app.infrastructure.tls import tls_verify

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 0.8


@dataclass(frozen=True)
class ExchangeResult:
    user_id: str
    username: str | None
    grant_token: str | None
    expires_in: int | None


class PlatformClient:
    """Read-only client for the greening platform. No write methods."""

    def __init__(self, base_url: str, service_token: str) -> None:
        self._base = base_url.rstrip("/")
        self._service_token = service_token.strip()
        self._client = httpx.Client(
            timeout=DEFAULT_TIMEOUT,
            verify=tls_verify(),
            headers={"Accept": "application/json"},
        )

    @property
    def enabled(self) -> bool:
        return bool(self._base and self._service_token)

    def close(self) -> None:
        self._client.close()

    def exchange(self, code: str) -> ExchangeResult | None:
        if not self.enabled:
            logger.warning("platform exchange skipped: service token is empty")
            return None
        try:
            response = self._client.post(
                f"{self._base}/api/v1/auth/bot/exchange/",
                headers={
                    "X-Service-Token": self._service_token,
                    "Content-Type": "application/json",
                },
                json={"code": code},
            )
        except httpx.HTTPError:
            logger.warning("platform exchange transport error", exc_info=True)
            return None
        if response.status_code >= 400:
            logger.warning("platform exchange HTTP %s", response.status_code)
            return None
        data = _as_dict(response.json())
        user_id = data.get("user_id") or data.get("id")
        if user_id is None:
            logger.warning("platform exchange returned no user_id")
            return None
        username = data.get("username")
        grant = _as_dict(data.get("grant"))
        grant_token = grant.get("token") or data.get("grant_token") or data.get("token")
        expires_in = grant.get("expires_in") or data.get("expires_in")
        return ExchangeResult(
            user_id=str(user_id),
            username=str(username) if username else None,
            grant_token=str(grant_token) if grant_token else None,
            expires_in=int(expires_in) if isinstance(expires_in, int) else None,
        )

    def get_plant(
        self,
        *,
        platform_user_id: str,
        plant_id: str,
        grant_token: str | None,
    ) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        headers = {"X-Service-Token": self._service_token}
        if grant_token:
            headers["Authorization"] = f"Bearer {grant_token}"
        headers["X-Platform-User-Id"] = platform_user_id
        url = f"{self._base}/api/v1/plants/{plant_id}/"
        try:
            response = self._client.get(url, headers=headers)
        except httpx.HTTPError:
            logger.warning("platform get_plant transport error", exc_info=True)
            return None
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            logger.warning("platform get_plant HTTP %s", response.status_code)
            return None
        data = response.json()
        return data if isinstance(data, dict) else None


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def format_plant_context(plant: dict[str, Any]) -> str:
    """Compact passport block for the model; never include people names."""
    skip = {
        "owner",
        "user",
        "student",
        "teacher",
        "email",
        "phone",
        "username",
        "first_name",
        "last_name",
        "full_name",
    }
    lines: list[str] = []
    for key, value in plant.items():
        if key.lower() in skip or value in (None, "", [], {}):
            continue
        if isinstance(value, (dict, list)):
            continue
        lines.append(f"{key}: {value}")
        if len(lines) >= 24:
            break
    if not lines:
        return ""
    header = "Паспорт растения с платформы (только эти факты):"
    return header + "\n" + "\n".join(lines)
