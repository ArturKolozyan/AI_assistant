from __future__ import annotations

from dataclasses import dataclass


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class IncomingText:
    chat_id: str
    text: str
    message_id: str | None


def extract_user_text_message(payload: object) -> IncomingText | None:
    """Return chat text for a new user message; ignore everything else.

    Personal fields such as name or username are never read into the result.
    """
    if not isinstance(payload, dict):
        return None
    update_type = payload.get("update_type")
    # Only a new message is a new question. Edits are ignored on purpose.
    if update_type != "message_created":
        return None
    message = payload.get("message")
    if not isinstance(message, dict):
        return None
    sender = _as_dict(message.get("sender"))
    if sender.get("is_bot") is True:
        return None
    body = _as_dict(message.get("body"))
    text = body.get("text") or message.get("text")
    if not isinstance(text, str) or not text.strip():
        return None
    recipient = _as_dict(message.get("recipient"))
    chat_id = recipient.get("chat_id") or recipient.get("chatId") or message.get("chat_id")
    if chat_id is None:
        chat_id = sender.get("user_id") or sender.get("userId")
    if chat_id is None:
        return None
    mid = body.get("mid")
    message_id = str(mid).strip() if isinstance(mid, str) and mid.strip() else None
    return IncomingText(chat_id=str(chat_id), text=text.strip(), message_id=message_id)


def extract_bot_started(payload: object) -> tuple[str, str | None] | None:
    """Return (chat_id, start_payload) for bot_started; never keep user PII."""
    if not isinstance(payload, dict):
        return None
    if payload.get("update_type") != "bot_started":
        return None
    chat_id = payload.get("chat_id") or payload.get("chatId")
    if chat_id is None:
        user = _as_dict(payload.get("user"))
        chat_id = user.get("user_id") or user.get("userId")
    if chat_id is None:
        return None
    raw = payload.get("payload")
    if raw is not None and not isinstance(raw, str):
        raw = None
    return (str(chat_id), raw)
