from __future__ import annotations


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def extract_user_text_message(payload: object) -> tuple[str, str] | None:
    """Return (chat_id, text) for a user text message; ignore everything else.

    Personal fields such as name or username are never read into the result.
    """
    if not isinstance(payload, dict):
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
    return (str(chat_id), text.strip())
