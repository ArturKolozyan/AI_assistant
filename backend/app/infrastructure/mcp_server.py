from __future__ import annotations

import base64
import json
import secrets
from dataclasses import dataclass
from typing import Any

from app.domain.platform_reads import GET_PATHS, allowed_get_path
from app.infrastructure.platform_api import ExchangeResult, PlatformClient

PROTOCOL_VERSION = "2025-03-26"

TOOLS = [
    {
        "name": "list_get_endpoints",
        "description": "Список GET-путей платформы, которые можно прочитать через этот MCP.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "platform_get",
        "description": "Один GET к платформе. Запись через этот инструмент недоступна.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "query": {"type": "object", "additionalProperties": {"type": "string"}},
                "grant_token": {"type": "string"},
                "platform_user_id": {"type": "string"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "platform_link_exchange",
        "description": (
            "Обмен одноразового кода привязки: POST /api/v1/auth/bot/exchange/. "
            "Другие методы записи через MCP недоступны."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class McpHttpResult:
    status: int
    body: object | None = None
    session_id: str | None = None


class McpSessions:
    def __init__(self) -> None:
        self._state: dict[str, str] = {}

    def create(self) -> str:
        session_id = secrets.token_urlsafe(32)
        self._state[session_id] = "initialized"
        return session_id

    def get(self, session_id: str) -> str | None:
        return self._state.get(session_id)

    def mark_ready(self, session_id: str) -> None:
        if session_id in self._state:
            self._state[session_id] = "ready"

    def drop(self, session_id: str) -> bool:
        return self._state.pop(session_id, None) is not None


def handle_mcp_payload(
    payload: object,
    platform: PlatformClient,
    sessions: McpSessions,
    session_id: str | None,
) -> McpHttpResult:
    if isinstance(payload, list):
        return _handle_batch(payload, platform, sessions, session_id)
    if not isinstance(payload, dict):
        return McpHttpResult(400, _error(None, -32600, "Invalid Request"))
    return _handle_single(payload, platform, sessions, session_id, in_batch=False)


def _handle_batch(
    payload: list[object],
    platform: PlatformClient,
    sessions: McpSessions,
    session_id: str | None,
) -> McpHttpResult:
    if not payload:
        return McpHttpResult(400, _error(None, -32600, "Invalid Request"))
    if any(isinstance(item, dict) and item.get("method") == "initialize" for item in payload):
        return McpHttpResult(400, _error(None, -32600, "Invalid Request"))
    responses: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            responses.append(_error(None, -32600, "Invalid Request"))
            continue
        outcome = _handle_single(item, platform, sessions, session_id, in_batch=True)
        if outcome.status >= 400 and outcome.body is None:
            return outcome
        if isinstance(outcome.body, dict):
            responses.append(outcome.body)
    if not responses:
        return McpHttpResult(202)
    return McpHttpResult(200, responses)


def _handle_single(
    payload: dict[str, Any],
    platform: PlatformClient,
    sessions: McpSessions,
    session_id: str | None,
    *,
    in_batch: bool,
) -> McpHttpResult:
    method = payload.get("method")
    has_id = "id" in payload
    req_id = payload.get("id")
    is_response = method is None and ("result" in payload or "error" in payload)
    is_notification = isinstance(method, str) and not has_id

    if payload.get("jsonrpc") != "2.0":
        if is_notification or is_response:
            return McpHttpResult(202)
        return McpHttpResult(200, _error(req_id if has_id else None, -32600, "Invalid Request"))

    if method == "initialize":
        if in_batch or not has_id:
            return McpHttpResult(400, _error(None, -32600, "Invalid Request"))
        created = sessions.create()
        version = PROTOCOL_VERSION
        params = payload.get("params")
        if isinstance(params, dict) and isinstance(params.get("protocolVersion"), str):
            requested = params["protocolVersion"]
            if requested == PROTOCOL_VERSION:
                version = requested
        return McpHttpResult(
            200,
            _result(
                req_id,
                {
                    "protocolVersion": version,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ukorenis-platform-mcp", "version": "1.0.0"},
                },
            ),
            session_id=created,
        )

    if is_notification or is_response:
        if not session_id:
            return McpHttpResult(400)
        if sessions.get(session_id) is None:
            return McpHttpResult(404)
        if method == "notifications/initialized" and session_id:
            sessions.mark_ready(session_id)
        return McpHttpResult(202)

    if not isinstance(method, str) or not has_id:
        return McpHttpResult(200, _error(req_id if has_id else None, -32600, "Invalid Request"))

    if not session_id:
        return McpHttpResult(400, _error(req_id, -32600, "Missing session"))
    state = sessions.get(session_id)
    if state is None:
        return McpHttpResult(404)
    if method != "ping" and state != "ready":
        return McpHttpResult(
            200,
            _error(req_id, -32002, "Server not initialized"),
        )

    if method == "ping":
        return McpHttpResult(200, _result(req_id, {}))
    if method == "tools/list":
        return McpHttpResult(200, _result(req_id, {"tools": TOOLS}))
    if method == "tools/call":
        params = payload.get("params")
        if not isinstance(params, dict):
            return McpHttpResult(200, _error(req_id, -32602, "Invalid params"))
        return McpHttpResult(200, _call_tool(req_id, params, platform))
    return McpHttpResult(200, _error(req_id, -32601, "Method not found"))


def _call_tool(
    req_id: object,
    params: dict[str, Any],
    platform: PlatformClient,
) -> dict[str, Any]:
    name = params.get("name")
    arguments = params.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return _error(req_id, -32602, "Invalid params")
    if name == "list_get_endpoints":
        return _tool_text(req_id, json.dumps(list(GET_PATHS), ensure_ascii=False))
    if name == "platform_link_exchange":
        return _exchange(req_id, arguments, platform)
    if name != "platform_get":
        return _error(req_id, -32602, "Unknown tool")
    path = arguments.get("path")
    if not isinstance(path, str) or allowed_get_path(path) is None:
        return _tool_text(req_id, "path is not an allowed GET", is_error=True)
    query = _query(arguments.get("query"))
    if query is None and arguments.get("query") not in (None, {}):
        return _tool_text(req_id, "query must be an object of strings", is_error=True)
    grant = arguments.get("grant_token")
    user_id = arguments.get("platform_user_id")
    response = platform.get(
        path,
        query=query,
        grant_token=grant if isinstance(grant, str) and grant else None,
        platform_user_id=user_id if isinstance(user_id, str) and user_id else None,
    )
    if response is None:
        return _tool_text(req_id, "platform GET failed", is_error=True)
    if response.content_type.startswith("image/"):
        return _result(
            req_id,
            {
                "content": [
                    {
                        "type": "image",
                        "data": base64.b64encode(response.body).decode("ascii"),
                        "mimeType": response.content_type,
                    }
                ],
                "isError": response.status_code >= 400,
                "structuredContent": {"status_code": response.status_code},
            },
        )
    text = response.body.decode("utf-8", errors="replace")
    return _result(
        req_id,
        {
            "content": [{"type": "text", "text": text}],
            "isError": response.status_code >= 400,
            "structuredContent": {
                "status_code": response.status_code,
                "content_type": response.content_type,
            },
        },
    )


def _exchange(
    req_id: object,
    arguments: dict[str, Any],
    platform: PlatformClient,
) -> dict[str, Any]:
    code = arguments.get("code")
    if not isinstance(code, str) or not code.strip():
        return _tool_text(req_id, "code is required", is_error=True)
    result = platform.exchange(code.strip())
    if result is None:
        return _tool_text(req_id, "platform exchange failed", is_error=True)
    payload = _exchange_payload(result)
    return _result(
        req_id,
        {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            "isError": False,
            "structuredContent": payload,
        },
    )


def _exchange_payload(result: ExchangeResult) -> dict[str, object]:
    return {
        "user_id": result.user_id,
        "username": result.username,
        "grant_token": result.grant_token,
        "expires_in": result.expires_in,
    }


def _query(value: object) -> dict[str, str] | None:
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        return None
    query: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not isinstance(item, (str, int)):
            return None
        query[key] = str(item)
    return query


def _tool_text(req_id: object, text: str, *, is_error: bool = False) -> dict[str, Any]:
    return _result(req_id, {"content": [{"type": "text", "text": text}], "isError": is_error})


def _result(req_id: object, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
