from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import parse_qs, urlsplit

from app.infrastructure.mcp_client import McpClient
from app.infrastructure.platform_api import ExchangeResult, PlatformClient, PlatformResponse

logger = logging.getLogger(__name__)


class PlatformReads:
    """GET to the platform, through MCP when the MCP token is configured."""

    def __init__(self, platform: PlatformClient, mcp: McpClient) -> None:
        self._platform = platform
        self._mcp = mcp

    @property
    def enabled(self) -> bool:
        return self._platform.enabled

    def get(
        self,
        path: str,
        *,
        query: dict[str, str] | None = None,
        platform_user_id: str | None = None,
        grant_token: str | None = None,
    ) -> PlatformResponse | None:
        split = urlsplit(path)
        clean = split.path
        merged = dict(query or {})
        for key, values in parse_qs(split.query).items():
            if values:
                merged[key] = values[0]
        if self._mcp.enabled:
            return self._mcp.platform_get(
                clean,
                query=merged or None,
                platform_user_id=platform_user_id,
                grant_token=grant_token,
            )
        return self._platform.get(
            clean,
            query=merged or None,
            platform_user_id=platform_user_id,
            grant_token=grant_token,
        )

    def exchange(self, code: str) -> ExchangeResult | None:
        if not self._platform.enabled:
            return None
        if self._mcp.enabled:
            return self._mcp.exchange(code)
        return self._platform.exchange(code)

    def get_plant(
        self,
        *,
        platform_user_id: str,
        plant_id: str,
        grant_token: str | None,
    ) -> tuple[dict[str, Any] | None, int | None]:
        if not self._platform.enabled:
            return None, None
        if not plant_id.isdigit():
            return None, None
        response = self.get(
            f"/api/v1/plants/{plant_id}/",
            platform_user_id=platform_user_id,
            grant_token=grant_token,
        )
        if response is None:
            return None, None
        if response.status_code >= 400:
            return None, response.status_code
        try:
            data = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, response.status_code
        if not isinstance(data, dict):
            return None, response.status_code
        return data, response.status_code

    def get_bytes(
        self,
        path: str,
        *,
        platform_user_id: str | None = None,
        grant_token: str | None = None,
    ) -> tuple[tuple[str, bytes] | None, int | None]:
        response = self.get(
            path,
            platform_user_id=platform_user_id,
            grant_token=grant_token,
        )
        if response is None:
            return None, None
        if response.status_code >= 400 or not response.body:
            return None, response.status_code
        return (response.content_type, response.body), response.status_code
