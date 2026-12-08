from __future__ import annotations

import asyncio
import hmac
import json

from fastapi import BackgroundTasks, Header, HTTPException, Request, Response

from app.bootstrap.deps import get_settings, process_bot_started, process_incoming_text
from app.domain.incoming import extract_bot_started, extract_user_text_message

_MAX_BODY_BYTES = 64_000
_MAX_TEXT_CHARS = 2_000


async def handle_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_max_bot_api_secret: str | None = Header(default=None, alias="X-Max-Bot-Api-Secret"),
) -> Response:
    settings = get_settings()
    expected = settings.max_webhook_secret
    if not expected:
        raise HTTPException(status_code=403, detail="Forbidden")
    provided = x_max_bot_api_secret or ""
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Forbidden")

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > _MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Payload too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Bad request") from None

    raw = await request.body()
    if len(raw) > _MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Payload too large")

    payload: object
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = None

    started = extract_bot_started(payload)
    if started is not None:
        chat_id, start_payload = started
        background_tasks.add_task(_run_bot_started, chat_id, start_payload)
        return Response(status_code=200)

    extracted = extract_user_text_message(payload)
    if extracted is not None:
        text = extracted.text
        if len(text) > _MAX_TEXT_CHARS:
            text = text[:_MAX_TEXT_CHARS]
        background_tasks.add_task(
            _run_incoming,
            extracted.chat_id,
            text,
            extracted.message_id,
        )
    return Response(status_code=200)


async def _run_incoming(chat_id: str, text: str, message_id: str | None) -> None:
    await asyncio.to_thread(process_incoming_text, chat_id, text, message_id)


async def _run_bot_started(chat_id: str, start_payload: str | None) -> None:
    await asyncio.to_thread(process_bot_started, chat_id, start_payload)
