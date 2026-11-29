from __future__ import annotations

import time

import psycopg
from psycopg.types.json import Json

SCHEMA = """
CREATE TABLE IF NOT EXISTS dialog_windows (
    chat_id TEXT PRIMARY KEY,
    messages JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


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
        messages = row[0]
        if not isinstance(messages, list):
            return []
        result: list[dict[str, str]] = []
        for item in messages:
            if isinstance(item, dict) and item.get("text"):
                result.append(
                    {
                        "role": "assistant" if item.get("role") == "assistant" else "user",
                        "text": str(item["text"]),
                    }
                )
        return result

    def save(self, chat_id: str, messages: list[dict[str, str]]) -> None:
        with psycopg.connect(self._database_url) as connection:
            connection.execute(
                """
                INSERT INTO dialog_windows (chat_id, messages, updated_at)
                VALUES (%s, %s, now())
                ON CONFLICT (chat_id)
                DO UPDATE SET messages = EXCLUDED.messages, updated_at = now()
                """,
                (chat_id, Json(messages)),
            )
            connection.commit()
