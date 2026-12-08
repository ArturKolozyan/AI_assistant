from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote_plus


@dataclass(frozen=True)
class LinkStart:
    code: str


@dataclass(frozen=True)
class AskStart:
    plant_id: str
    question: str


def parse_start_payload(raw: str | None) -> LinkStart | AskStart | None:
    """Parse Max deep-link payload (bot_started.payload), not chat text."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) > 128:
        text = text[:128]

    lower = text.lower()
    if lower.startswith("ask:"):
        body = text[4:]
        plant_id, sep, rest = body.partition(":")
        plant_id = plant_id.strip()
        question = unquote_plus(rest.strip()) if sep else ""
        if not plant_id or not question:
            return None
        return AskStart(plant_id=plant_id, question=question)

    if lower.startswith("link:"):
        code = text[5:].strip()
        return LinkStart(code=code) if code else None

    # One-time link code from the platform (digits / short token).
    if ":" not in text and " " not in text:
        return LinkStart(code=text)
    return None
