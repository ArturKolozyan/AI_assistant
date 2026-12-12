from __future__ import annotations

import base64
import json
import logging

import httpx

from app.infrastructure.platform_api import ExchangeResult, PlatformResponse
from app.infrastructure.tls import tls_verify

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2025-03-26"


class McpClient:
    """Calls this service's MCP server for platform reads and link-code exchange."""

    def __init__(self, url: str, token: str) -> None:
        self._url = url
        self._token = token.strip()
        self._client = httpx.Client(timeout=8.0, verify=tls_verify())
        self._next_id = 1
        self._session_id: str | None = None
        self._ready = False

    @property
    def enabled(self) -> bool:
        return bool(self._url and self._token)

    def close(self) -> None:
        self._client.close()

    def platform_get(
        self,
        path: str,
        *,
        query: dict[str, str] | None = None,
        platform_user_id: str | None = None,
        grant_token: str | None = None,
    ) -> PlatformResponse | None:
        arguments: dict[str, object] = {"path": path}
        if query:
            arguments["query"] = query
        if grant_token:
            arguments["grant_token"] = grant_token
        if platform_user_id:
            arguments["platform_user_id"] = platform_user_id
        result = self._call_tool("platform_get", arguments)
        if result is None:
            return None
        structured = result.get("structuredContent")
        if result.get("isError") is True and not (
            isinstance(structured, dict) and isinstance(structured.get("status_code"), int)
        ):
            return None
        status = 200
        content_type = "application/json"
        if isinstance(structured, dict):
            if isinstance(structured.get("status_code"), int):
                status = structured["status_code"]
            if isinstance(structured.get("content_type"), str):
                content_type = structured["content_type"]
        elif result.get("isError") is True:
            return None
        content = result.get("content")
        if not isinstance(content, list) or not content or not isinstance(content[0], dict):
            return None
        item = content[0]
        if item.get("type") == "image" and isinstance(item.get("data"), str):
            mime = item.get("mimeType")
            if isinstance(mime, str) and mime:
                content_type = mime
            try:
                body = base64.b64decode(item["data"])
            except (ValueError, TypeError):
                return None
            return PlatformResponse(status, content_type, body)
        text = item.get("text")
        if not isinstance(text, str):
            return None
        return PlatformResponse(status, content_type, text.encode("utf-8"))

    def exchange(self, code: str) -> ExchangeResult | None:
        result = self._call_tool("platform_link_exchange", {"code": code})
        if result is None or result.get("isError") is True:
            return None
        structured = result.get("structuredContent")
        data = structured if isinstance(structured, dict) else None
        if data is None:
            content = result.get("content")
            if isinstance(content, list) and content and isinstance(content[0], dict):
                text = content[0].get("text")
                if isinstance(text, str):
                    try:
                        parsed = json.loads(text)
                    except json.JSONDecodeError:
                        parsed = None
                    if isinstance(parsed, dict):
                        data = parsed
        if data is None:
            return None
        user_id = data.get("user_id")
        if user_id is None:
            return None
        username = data.get("username")
        grant = data.get("grant_token")
        expires = data.get("expires_in")
        return ExchangeResult(
            user_id=str(user_id),
            username=str(username) if username else None,
            grant_token=str(grant) if grant else None,
            expires_in=expires if isinstance(expires, int) and expires > 0 else None,
        )

    def _call_tool(self, name: str, arguments: dict[str, object]) -> dict | None:
        if not self.enabled:
            return None
        if not self._ensure_ready() and not self._ensure_ready():
            return None
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        if response is None:
            return None
        if response.status_code == 404:
            self._ready = False
            self._session_id = None
            if not self._ensure_ready():
                return None
            response = self._post(
                {
                    "jsonrpc": "2.0",
                    "id": self._id(),
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
            )
            if response is None:
                return None
        if response.status_code >= 400:
            logger.warning("MCP %s HTTP %s", name, response.status_code)
            return None
        try:
            payload = response.json()
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict) or "result" not in payload:
            return None
        result = payload["result"]
        return result if isinstance(result, dict) else None

    def _ensure_ready(self) -> bool:
        if self._ready and self._session_id:
            return True
        init_id = self._id()
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": init_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "ukorenis-bot", "version": "1.0.0"},
                },
            },
            session=False,
        )
        if response is None or response.status_code >= 400:
            logger.warning("MCP initialize failed")
            return False
        try:
            payload = response.json()
        except json.JSONDecodeError:
            return False
        if not isinstance(payload, dict) or "result" not in payload:
            return False
        session_id = response.headers.get("mcp-session-id")
        if not session_id:
            logger.warning("MCP initialize returned no session")
            return False
        self._session_id = session_id
        notified = self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        if notified is None or notified.status_code != 202:
            logger.warning("MCP initialized notification failed")
            self._session_id = None
            return False
        self._ready = True
        return True

    def _post(self, payload: dict, *, session: bool = True) -> httpx.Response | None:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if session and self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        try:
            return self._client.post(self._url, headers=headers, json=payload)
        except httpx.HTTPError:
            logger.warning("MCP transport error", exc_info=True)
            return None

    def _id(self) -> int:
        req_id = self._next_id
        self._next_id += 1
        return req_id
