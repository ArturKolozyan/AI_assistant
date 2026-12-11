from __future__ import annotations

MAX_WINDOW_CHARS = 8000
MODEL_CONTEXT_CHARS = 1000


def _size(messages: list[dict[str, str]]) -> int:
    return sum(len(item.get("role", "")) + len(item.get("text", "")) for item in messages)


def append_turn(messages: list[dict[str, str]], role: str, text: str) -> list[dict[str, str]]:
    text = text.strip()
    if not text:
        return list(messages)
    updated = [dict(item) for item in messages]
    updated.append({"role": role, "text": text})
    while _size(updated) > MAX_WINDOW_CHARS and len(updated) > 1:
        updated = updated[1:]
    if _size(updated) > MAX_WINDOW_CHARS and updated:
        overflow = _size(updated) - MAX_WINDOW_CHARS
        last = updated[-1]["text"]
        if overflow < len(last):
            updated[-1]["text"] = last[overflow:]
        else:
            updated[-1]["text"] = last[:1]
    return updated


def append_turns(
    messages: list[dict[str, str]], turns: list[dict[str, str]]
) -> list[dict[str, str]]:
    updated = list(messages)
    for item in turns:
        updated = append_turn(updated, item.get("role", "user"), item.get("text", ""))
    return updated


def _clip_tail(text: str, limit: int) -> str:
    text = text.strip()
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    cut = text[:limit].rstrip()
    space = cut.rfind(" ")
    if space >= limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:")


def recent_exchange(
    window: list[dict[str, str]],
    limit: int = MODEL_CONTEXT_CHARS,
) -> list[dict[str, str]]:
    """Last user question and the bot reply after it, capped for the model."""
    if not window or limit <= 0:
        return []
    last_user = None
    for index in range(len(window) - 1, -1, -1):
        if window[index].get("role") != "assistant":
            last_user = index
            break
    if last_user is None:
        tail = [dict(window[-1])]
    else:
        tail = [dict(item) for item in window[last_user:]]
    user_text = ""
    assistant_parts: list[str] = []
    for item in tail:
        piece = str(item.get("text", "")).strip()
        if not piece:
            continue
        if item.get("role") == "assistant":
            assistant_parts.append(piece)
        elif not user_text:
            user_text = piece
    result: list[dict[str, str]] = []
    remaining = limit
    if user_text:
        kept = user_text if len(user_text) <= remaining else _clip_tail(user_text, remaining)
        if kept:
            result.append({"role": "user", "text": kept})
            remaining -= len(kept)
    assistant_text = " ".join(assistant_parts).strip()
    if assistant_text and remaining > 0:
        kept = _clip_tail(assistant_text, remaining)
        if kept:
            result.append({"role": "assistant", "text": kept})
    return result
