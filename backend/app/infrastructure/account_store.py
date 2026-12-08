from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS platform_links (
    chat_id TEXT PRIMARY KEY,
    platform_user_id TEXT NOT NULL,
    grant_token TEXT,
    grant_expires_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

GRANT_TTL = timedelta(days=30)


@dataclass(frozen=True)
class PlatformLink:
    chat_id: str
    platform_user_id: str
    grant_token: str | None
    grant_expires_at: datetime | None

    @property
    def grant_valid(self) -> bool:
        if not self.grant_token or self.grant_expires_at is None:
            return False
        return self.grant_expires_at > datetime.now(UTC)


class AccountStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def initialize(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(SCHEMA)
            connection.commit()

    def upsert_link(
        self,
        chat_id: str,
        platform_user_id: str,
        grant_token: str | None,
        expires_in: int | None,
    ) -> PlatformLink:
        expires_at: datetime | None = None
        if grant_token:
            if expires_in and expires_in > 0:
                seconds = expires_in
            else:
                seconds = int(GRANT_TTL.total_seconds())
            expires_at = datetime.now(UTC) + timedelta(seconds=seconds)
        with self._pool.connection() as connection:
            connection.execute(
                """
                INSERT INTO platform_links (
                    chat_id, platform_user_id, grant_token, grant_expires_at, updated_at
                )
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (chat_id) DO UPDATE SET
                    platform_user_id = EXCLUDED.platform_user_id,
                    grant_token = EXCLUDED.grant_token,
                    grant_expires_at = EXCLUDED.grant_expires_at,
                    updated_at = now()
                """,
                (chat_id, str(platform_user_id), grant_token, expires_at),
            )
            connection.commit()
        return PlatformLink(chat_id, str(platform_user_id), grant_token, expires_at)

    def get(self, chat_id: str) -> PlatformLink | None:
        with self._pool.connection() as connection:
            row = connection.execute(
                """
                SELECT chat_id, platform_user_id, grant_token, grant_expires_at
                FROM platform_links WHERE chat_id = %s
                """,
                (chat_id,),
                prepare=False,
            ).fetchone()
        if row is None:
            return None
        if isinstance(row, dict):
            return PlatformLink(
                chat_id=str(row["chat_id"]),
                platform_user_id=str(row["platform_user_id"]),
                grant_token=row.get("grant_token"),
                grant_expires_at=row.get("grant_expires_at"),
            )
        return PlatformLink(
            chat_id=str(row[0]),
            platform_user_id=str(row[1]),
            grant_token=row[2],
            grant_expires_at=row[3],
        )

    def touch_grant(self, chat_id: str, seconds: int | None = None) -> None:
        delta = timedelta(seconds=seconds) if seconds and seconds > 0 else GRANT_TTL
        new_expiry = datetime.now(UTC) + delta
        with self._pool.connection() as connection:
            connection.execute(
                """
                UPDATE platform_links
                SET grant_expires_at = %s, updated_at = now()
                WHERE chat_id = %s AND grant_token IS NOT NULL
                """,
                (new_expiry, chat_id),
            )
            connection.commit()

    def delete(self, chat_id: str) -> None:
        with self._pool.connection() as connection:
            connection.execute("DELETE FROM platform_links WHERE chat_id = %s", (chat_id,))
            connection.commit()
