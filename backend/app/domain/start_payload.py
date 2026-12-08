from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote_plus


@dataclass(frozen=True)
class PlatformStart:
    """One deep-link from the SPA: always a link code, optional plant question."""

    code: str
    plant_id: str | None = None
    question: str | None = None


def parse_start_payload(raw: str | None) -> PlatformStart | None:
    """Parse Max deep-link payload (bot_started.payload), not chat text."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) > 128:
        text = text[:128]

    lower = text.lower()
    if lower.startswith("link:"):
        body = text[5:]
        return _parse_link_body(body)

    # Bare one-time code from the platform (digits / short token).
    if ":" not in text and " " not in text:
        return PlatformStart(code=text)
    return None


def _parse_link_body(body: str) -> PlatformStart | None:
    ask_at = body.lower().find(":ask:")
    if ask_at < 0:
        code = body.strip()
        return PlatformStart(code=code) if code else None

    code = body[:ask_at].strip()
    ask_body = body[ask_at + 5 :]
    plant_id, sep, rest = ask_body.partition(":")
    plant_id = plant_id.strip()
    question = unquote_plus(rest.strip()) if sep else ""
    if not code or not plant_id or not question:
        return None
    return PlatformStart(code=code, plant_id=plant_id, question=question)
