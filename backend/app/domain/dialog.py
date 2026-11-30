from __future__ import annotations

MAX_WINDOW_CHARS = 8000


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
