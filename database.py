import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import aiosqlite

from config import (
    BURST_MAX_REQUESTS,
    BURST_WINDOW,
    DATABASE_PATH,
    FREE_LIMIT,
    PREMIUM_LIMIT,
    RATE_LIMIT_WINDOW,
)

DEFAULT_SOURCE_LANGUAGE = "en"
DEFAULT_TARGET_LANGUAGE = "fa"

_UPDATE_LANGUAGE_SQL = {
    "source": "UPDATE user_settings SET source_language = ? WHERE user_id = ?",
    "target": "UPDATE user_settings SET target_language = ? WHERE user_id = ?",
}


@asynccontextmanager
async def connect():
    """Open a connection. Only a per-connection busy timeout is set; no PRAGMA
    that would modify the database file (WAL, user_version, ...) is used."""
    async with aiosqlite.connect(DATABASE_PATH, timeout=10) as db:
        yield db


async def init_db():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    # The schema below is byte-for-byte the existing one (CREATE ... IF NOT
    # EXISTS), so an existing bot.db and all of its rows are left untouched.
    async with connect() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                source_language TEXT NOT NULL DEFAULT 'en',
                target_language TEXT NOT NULL DEFAULT 'fa'
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS translation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                source_language TEXT NOT NULL,
                target_language TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'processing',
                recognized_text TEXT,
                translated_text TEXT,
                error_message TEXT,
                created_at REAL NOT NULL,
                completed_at REAL
            )
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_history_user_time
            ON translation_history(user_id, created_at)
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS user_subscriptions (
                user_id INTEGER PRIMARY KEY,
                plan TEXT NOT NULL DEFAULT 'free',
                expires_at TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES user_settings(user_id)
            )
        """)

        await db.commit()


def _limit_for(plan: str) -> int:
    return PREMIUM_LIMIT if plan == "premium" else FREE_LIMIT


async def _resolve_plan(db, user_id: int) -> tuple[str, str | None]:
    """Return (plan, expires_at) and downgrade an expired premium plan.

    The caller is responsible for committing. This is the single place that
    knows how plan expiry works.
    """
    cursor = await db.execute(
        "SELECT plan, expires_at FROM user_subscriptions WHERE user_id = ?",
        (user_id,),
    )
    row = await cursor.fetchone()

    if row is None:
        return "free", None

    plan, expires_at = row[0], row[1]

    if plan == "premium" and expires_at:
        expiration = datetime.fromisoformat(expires_at)

        if expiration <= datetime.now(UTC):
            await db.execute(
                """
                UPDATE user_subscriptions
                SET plan = 'free',
                    expires_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (user_id,),
            )
            return "free", None

    return plan, expires_at


async def get_user_settings(user_id: int):
    async with connect() as db:
        cursor = await db.execute(
            """
            SELECT source_language, target_language
            FROM user_settings
            WHERE user_id = ?
            """,
            (user_id,),
        )

        row = await cursor.fetchone()

        if row:
            return {
                "source_language": row[0],
                "target_language": row[1],
            }

        return {
            "source_language": DEFAULT_SOURCE_LANGUAGE,
            "target_language": DEFAULT_TARGET_LANGUAGE,
        }


async def update_user_language(
    user_id: int,
    role: str,
    language_code: str,
):
    if role not in _UPDATE_LANGUAGE_SQL:
        raise ValueError("Invalid language role")

    async with connect() as db:
        await db.execute(
            """
            INSERT INTO user_settings (user_id)
            VALUES (?)
            ON CONFLICT(user_id) DO NOTHING
            """,
            (user_id,),
        )

        await db.execute(_UPDATE_LANGUAGE_SQL[role], (language_code, user_id))

        await db.commit()


async def start_translation(
    user_id: int,
    source_language: str,
    target_language: str,
):
    """Register a request. Returns (translation_id, 0) or (None, retry_after)."""
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW
    burst_cutoff = now - BURST_WINDOW

    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")

        plan, _ = await _resolve_plan(db, user_id)
        max_requests = _limit_for(plan)

        # Burst limiter: counts EVERY attempt (any status) in a short window,
        # so failing/garbage requests cannot be used to hammer the backend.
        cursor = await db.execute(
            """
            SELECT COUNT(*), MIN(created_at)
            FROM translation_history
            WHERE user_id = ? AND created_at >= ?
            """,
            (user_id, burst_cutoff),
        )
        burst_count, burst_oldest = await cursor.fetchone()

        if burst_count >= BURST_MAX_REQUESTS:
            retry_after = max(1, int(burst_oldest + BURST_WINDOW - now) + 1)
            await db.rollback()
            return None, retry_after

        # Quota limiter (unchanged semantics): processing + completed only.
        cursor = await db.execute(
            """
            SELECT COUNT(*), MIN(created_at)
            FROM translation_history
            WHERE user_id = ?
            AND status IN ('processing', 'completed')
            AND created_at >= ?
            """,
            (user_id, cutoff),
        )

        count, oldest_request = await cursor.fetchone()

        if count >= max_requests:
            retry_after = max(
                1,
                int(oldest_request + RATE_LIMIT_WINDOW - now) + 1,
            )
            await db.rollback()
            return None, retry_after

        cursor = await db.execute(
            """
            INSERT INTO translation_history (
                user_id,
                source_language,
                target_language,
                status,
                created_at
            )
            VALUES (?, ?, ?, 'processing', ?)
            """,
            (user_id, source_language, target_language, now),
        )

        translation_id = cursor.lastrowid
        await db.commit()

        return translation_id, 0


async def finish_translation(
    translation_id: int,
    user_id: int,
    recognized_text: str,
    translated_text: str,
) -> bool:
    """Mark a 'processing' row as completed. Returns False if nothing changed."""
    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE translation_history
            SET status = 'completed',
                recognized_text = ?,
                translated_text = ?,
                completed_at = ?
            WHERE id = ? AND user_id = ? AND status = 'processing'
            """,
            (
                recognized_text,
                translated_text,
                time.time(),
                translation_id,
                user_id,
            ),
        )

        await db.commit()
        return cursor.rowcount > 0


async def fail_translation(
    translation_id: int,
    user_id: int,
    error_message: str,
) -> bool:
    """Mark a 'processing' row as failed. A completed row is never overwritten."""
    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE translation_history
            SET status = 'failed',
                error_message = ?,
                completed_at = ?
            WHERE id = ? AND user_id = ? AND status = 'processing'
            """,
            (
                error_message[:500],
                time.time(),
                translation_id,
                user_id,
            ),
        )

        await db.commit()
        return cursor.rowcount > 0


async def get_translation_history(
    user_id: int,
    limit: int = 5,
    offset: int = 0,
):
    limit = max(1, min(limit, 10))
    offset = max(0, offset)

    async with connect() as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            """
            SELECT
                id,
                source_language,
                target_language,
                status,
                recognized_text,
                translated_text,
                error_message,
                created_at
            FROM translation_history
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            (user_id, limit, offset),
        )

        rows = await cursor.fetchall()

        return [dict(row) for row in rows]


async def set_user_subscription(
    user_id: int,
    plan: str,
    days: int = 30,
):
    if plan not in ("free", "premium"):
        raise ValueError("Invalid subscription plan")

    expires_at = None

    if plan == "premium":
        expires_at = (datetime.now(UTC) + timedelta(days=days)).isoformat()

    async with connect() as db:
        await db.execute(
            """
            INSERT INTO user_subscriptions
                (user_id, plan, expires_at, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                plan = excluded.plan,
                expires_at = excluded.expires_at,
                updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, plan, expires_at),
        )

        await db.commit()


async def get_user_plan_status(user_id: int):
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW

    async with connect() as db:
        plan, expires_at = await _resolve_plan(db, user_id)
        await db.commit()

        max_requests = _limit_for(plan)

        cursor = await db.execute(
            """
            SELECT COUNT(*), MIN(created_at)
            FROM translation_history
            WHERE user_id = ?
            AND status IN ('processing', 'completed')
            AND created_at >= ?
            """,
            (user_id, cutoff),
        )

        used_requests, oldest = await cursor.fetchone()

        resets_in = 0
        if used_requests and oldest is not None:
            resets_in = max(0, int(oldest + RATE_LIMIT_WINDOW - now) + 1)

        return {
            "plan": plan,
            "expires_at": expires_at,
            "used_requests": used_requests,
            "max_requests": max_requests,
            "remaining_requests": max(0, max_requests - used_requests),
            "resets_in": resets_in,
        }


# ---------------------------------------------------------------------------
# Read-only helpers for the UI (no schema change). swap_user_languages only
# updates the user's own settings row, exactly like update_user_language.
# ---------------------------------------------------------------------------
_RECENT_SQL = {
    "source": """
        SELECT source_language FROM translation_history
        WHERE user_id = ? GROUP BY source_language
        ORDER BY MAX(created_at) DESC LIMIT ?
    """,
    "target": """
        SELECT target_language FROM translation_history
        WHERE user_id = ? GROUP BY target_language
        ORDER BY MAX(created_at) DESC LIMIT ?
    """,
}

_POPULAR_SQL = {
    "source": """
        SELECT source_language FROM translation_history
        WHERE status = 'completed' GROUP BY source_language
        ORDER BY COUNT(*) DESC LIMIT ?
    """,
    "target": """
        SELECT target_language FROM translation_history
        WHERE status = 'completed' GROUP BY target_language
        ORDER BY COUNT(*) DESC LIMIT ?
    """,
}


async def get_translation(user_id: int, translation_id: int):
    """One history row, only if it belongs to the user."""
    async with connect() as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            """
            SELECT id, source_language, target_language, status, recognized_text,
                   translated_text, error_message, created_at, completed_at
            FROM translation_history
            WHERE id = ? AND user_id = ?
            """,
            (translation_id, user_id),
        )

        row = await cursor.fetchone()

        return dict(row) if row else None


async def count_translations(user_id: int) -> int:
    async with connect() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM translation_history WHERE user_id = ?",
            (user_id,),
        )

        return (await cursor.fetchone())[0]


async def get_recent_languages(user_id: int, role: str, limit: int = 3) -> list[str]:
    if role not in _RECENT_SQL:
        raise ValueError("Invalid language role")

    async with connect() as db:
        cursor = await db.execute(_RECENT_SQL[role], (user_id, limit))
        return [row[0] for row in await cursor.fetchall()]


async def get_popular_languages(role: str, limit: int = 3) -> list[str]:
    if role not in _POPULAR_SQL:
        raise ValueError("Invalid language role")

    async with connect() as db:
        cursor = await db.execute(_POPULAR_SQL[role], (limit,))
        return [row[0] for row in await cursor.fetchall()]


async def swap_user_languages(user_id: int) -> tuple[str, str]:
    """Swap the user's source and target language. Returns the new (source, target)."""
    async with connect() as db:
        await db.execute(
            """
            INSERT INTO user_settings (user_id)
            VALUES (?)
            ON CONFLICT(user_id) DO NOTHING
            """,
            (user_id,),
        )

        # In SQLite the right-hand side uses the old values, so this is a true swap.
        await db.execute(
            """
            UPDATE user_settings
            SET source_language = target_language,
                target_language = source_language
            WHERE user_id = ?
            """,
            (user_id,),
        )

        await db.commit()

        cursor = await db.execute(
            "SELECT source_language, target_language FROM user_settings WHERE user_id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()

        return row[0], row[1]


async def get_admin_stats() -> dict:
    now = time.time()

    async with connect() as db:

        async def scalar(sql: str, params: tuple = ()):
            cursor = await db.execute(sql, params)
            return (await cursor.fetchone())[0]

        users = await scalar(
            """
            SELECT COUNT(*) FROM (
                SELECT user_id FROM user_settings
                UNION SELECT user_id FROM translation_history
                UNION SELECT user_id FROM user_subscriptions
            )
            """
        )
        active_24h = await scalar(
            "SELECT COUNT(DISTINCT user_id) FROM translation_history WHERE created_at >= ?",
            (now - 86400,),
        )
        active_7d = await scalar(
            "SELECT COUNT(DISTINCT user_id) FROM translation_history WHERE created_at >= ?",
            (now - 7 * 86400,),
        )
        last_24h = await scalar(
            "SELECT COUNT(*) FROM translation_history WHERE created_at >= ?",
            (now - 86400,),
        )
        premium = await scalar(
            "SELECT COUNT(*) FROM user_subscriptions WHERE plan = 'premium' AND expires_at > ?",
            (datetime.now(UTC).isoformat(),),
        )

        cursor = await db.execute("SELECT status, COUNT(*) FROM translation_history GROUP BY status")
        by_status = {row[0]: row[1] for row in await cursor.fetchall()}

        cursor = await db.execute(
            """
            SELECT source_language, target_language, COUNT(*)
            FROM translation_history
            WHERE status = 'completed'
            GROUP BY source_language, target_language
            ORDER BY COUNT(*) DESC
            LIMIT 5
            """
        )
        pairs = [(row[0], row[1], row[2]) for row in await cursor.fetchall()]

        return {
            "users": users,
            "active_24h": active_24h,
            "active_7d": active_7d,
            "premium": premium,
            "total": sum(by_status.values()),
            "completed": by_status.get("completed", 0),
            "failed": by_status.get("failed", 0),
            "processing": by_status.get("processing", 0),
            "last_24h": last_24h,
            "pairs": pairs,
        }


# ---------------------------------------------------------------------------
# OPT-IN data removal. Nothing below runs unless HISTORY_RETENTION_DAYS > 0 or
# ENABLE_DELETE_HISTORY=true. Rows are kept (the quota needs them); only the
# stored texts are cleared.
# ---------------------------------------------------------------------------
async def purge_old_texts(days: int) -> int:
    cutoff = time.time() - days * 86400

    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE translation_history
            SET recognized_text = NULL,
                translated_text = NULL
            WHERE created_at < ?
            AND (recognized_text IS NOT NULL OR translated_text IS NOT NULL)
            """,
            (cutoff,),
        )

        await db.commit()
        return cursor.rowcount


async def delete_user_texts(user_id: int) -> int:
    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE translation_history
            SET recognized_text = NULL,
                translated_text = NULL,
                error_message = NULL
            WHERE user_id = ?
            """,
            (user_id,),
        )

        await db.commit()
        return cursor.rowcount
