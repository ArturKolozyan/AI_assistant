from __future__ import annotations

import hmac
import json
from urllib.parse import urlsplit

from fastapi import Header, HTTPException, Request, Response

from app.bootstrap.deps import (
    dispatch_mcp,
    drop_mcp_session,
    mcp_access_token,
    platform_upstream,
)
from app.infrastructure.mcp_server import McpHttpResult


async def handle_mcp(
    request: Request,
    authorization: str | None = Header(default=None),
    x_mcp_token: str | None = Header(default=None, alias="X-MCP-Token"),
    mcp_session_id: str | None = Header(default=None, alias="Mcp-Session-Id"),
) -> Response:
    _check_origin(request)
    _check_token(authorization, x_mcp_token)

    if request.method == "GET":
        return Response(status_code=405)
    if request.method == "DELETE":
        if not mcp_session_id or not drop_mcp_session(mcp_session_id):
            return Response(status_code=404)
        return Response(status_code=200)

    raw = await request.body()
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return Response(
            content=json.dumps(
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            ),
            media_type="application/json",
            status_code=400,
        )
    if platform_upstream() is None:
        raise HTTPException(status_code=503, detail="Unavailable")
    result = dispatch_mcp(payload, mcp_session_id)
    return _to_response(result)


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None or origin == "":
        return
    parsed = urlsplit(origin)
    origin_host = (parsed.hostname or "").lower()
    request_host = (request.headers.get("host") or "").split(":")[0].lower()
    if parsed.scheme in {"http", "https"} and origin_host and origin_host == request_host:
        return
    raise HTTPException(status_code=403, detail="Forbidden")


def _check_token(authorization: str | None, x_mcp_token: str | None) -> None:
    expected = mcp_access_token().strip()
    if not expected:
        raise HTTPException(status_code=404, detail="Not found")
    provided = (x_mcp_token or "").strip()
    if not provided and authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer":
            provided = value.strip()
    if (
        not provided
        or len(provided) != len(expected)
        or not hmac.compare_digest(provided, expected)
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")


def _to_response(result: McpHttpResult) -> Response:
    headers = {}
    if result.session_id:
        headers["Mcp-Session-Id"] = result.session_id
    if result.body is None:
        return Response(status_code=result.status, headers=headers)
    return Response(
        content=json.dumps(result.body, ensure_ascii=False),
        media_type="application/json",
        status_code=result.status,
        headers=headers,
    )
