from __future__ import annotations

import asyncio
import hmac
import json

from fastapi import BackgroundTasks, Header, HTTPException, Request, Response

from app.bootstrap.deps import get_settings, process_incoming_text
from app.domain.incoming import extract_user_text_message


async def handle_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_max_bot_api_secret: str | None = Header(default=None, alias="X-Max-Bot-Api-Secret"),
) -> Response:
    settings = get_settings()
    expected = settings.max_webhook_secret
    if expected:
        provided = x_max_bot_api_secret or ""
        if not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=403, detail="Forbidden")
    raw = await request.body()
    payload: object
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    extracted = extract_user_text_message(payload)
    if extracted is not None:
        chat_id, text = extracted
        background_tasks.add_task(_run_incoming, chat_id, text)
    return Response(status_code=200)


async def _run_incoming(chat_id: str, text: str) -> None:
    await asyncio.to_thread(process_incoming_text, chat_id, text)
