"""PostgreSQL-backed cross-worker rate-limit counters (DEC-16 Option A)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session


class PostgresRateLimiter:
    """Atomic fixed-window counter stored in PostgreSQL (shared across all API workers)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def hit(self, *, bucket_key: str, limit: int, window_seconds: int) -> bool:
        """Increment bucket atomically; returns True if allowed, False if limit exceeded."""
        now = datetime.now(UTC)
        epoch = int(now.timestamp())
        window_epoch = (epoch // window_seconds) * window_seconds
        window_start = datetime.fromtimestamp(window_epoch, tz=UTC)
        expires_at = window_start + timedelta(seconds=window_seconds * 2)

        row = self._db.execute(
            text(
                """
                INSERT INTO rate_limit_counters (bucket_key, window_start, count, expires_at)
                VALUES (:bucket_key, :window_start, 1, :expires_at)
                ON CONFLICT (bucket_key, window_start)
                DO UPDATE SET count = rate_limit_counters.count + 1
                RETURNING count
                """
            ),
            {
                "bucket_key": bucket_key[:160],
                "window_start": window_start,
                "expires_at": expires_at,
            },
        ).scalar_one()
        self._db.commit()
        return int(row) <= limit
