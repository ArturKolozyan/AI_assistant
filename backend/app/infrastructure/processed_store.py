from __future__ import annotations

import logging

from psycopg_pool import ConnectionPool

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS processed_messages (
    message_id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS processed_messages_processed_at_idx
    ON processed_messages (processed_at);
"""

_RETENTION_DAYS = 14
_CLEAN_EVERY = 100


class ProcessedMessageStore:
    """Exactly-once claim for Max message ids across webhook retries."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool
        self._ops = 0

    def initialize(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(SCHEMA)
            connection.commit()

    def try_claim(self, message_id: str, chat_id: str) -> bool:
        claimed = False
        with self._pool.connection() as connection:
            row = connection.execute(
                """
                INSERT INTO processed_messages (message_id, chat_id, processed_at)
                VALUES (%s, %s, now())
                ON CONFLICT (message_id) DO NOTHING
                RETURNING message_id
                """,
                (message_id, chat_id),
            ).fetchone()
            connection.commit()
            claimed = row is not None
        self._ops += 1
        if self._ops % _CLEAN_EVERY == 0:
            self._cleanup()
        return claimed

    def _cleanup(self) -> None:
        try:
            with self._pool.connection() as connection:
                connection.execute(
                    """
                    DELETE FROM processed_messages
                    WHERE processed_at < now() - (%s * interval '1 day')
                    """,
                    (_RETENTION_DAYS,),
                )
                connection.commit()
        except Exception:
            logger.warning("processed_messages cleanup failed", exc_info=True)
