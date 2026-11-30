from __future__ import annotations

import time

import psycopg
from psycopg.types.json import Json

from app.domain.dialog import append_turns

SCHEMA = """
CREATE TABLE IF NOT EXISTS dialog_windows (
    chat_id TEXT PRIMARY KEY,
    messages JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def _coerce_messages(raw: object) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    result: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("text"):
            result.append(
                {
                    "role": "assistant" if item.get("role") == "assistant" else "user",
                    "text": str(item["text"]),
                }
            )
    return result


class DialogStore:
    def __init__(self, database_url: str) -> None:
        self._database_url = database_url

    def initialize(self) -> None:
        last_error: Exception | None = None
        for attempt in range(10):
            try:
                with psycopg.connect(self._database_url) as connection:
                    connection.execute(SCHEMA)
                    connection.commit()
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                time.sleep(0.5 * (attempt + 1))
        if last_error is not None:
            raise last_error

    def load(self, chat_id: str) -> list[dict[str, str]]:
        with psycopg.connect(self._database_url) as connection:
            row = connection.execute(
                "SELECT messages FROM dialog_windows WHERE chat_id = %s",
                (chat_id,),
            ).fetchone()
        if row is None:
            return []
        return _coerce_messages(row[0])

    def append(self, chat_id: str, turns: list[dict[str, str]]) -> None:
        with psycopg.connect(self._database_url) as connection:
            with connection.transaction():
                connection.execute(
                    """
                    INSERT INTO dialog_windows (chat_id, messages, updated_at)
                    VALUES (%s, '[]'::jsonb, now())
                    ON CONFLICT (chat_id) DO NOTHING
                    """,
                    (chat_id,),
                )
                row = connection.execute(
                    "SELECT messages FROM dialog_windows WHERE chat_id = %s FOR UPDATE",
                    (chat_id,),
                ).fetchone()
                current = _coerce_messages(row[0] if row else [])
                updated = append_turns(current, turns)
                connection.execute(
                    """
                    UPDATE dialog_windows
                    SET messages = %s, updated_at = now()
                    WHERE chat_id = %s
                    """,
                    (Json(updated), chat_id),
                )
