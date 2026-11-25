import time
from pathlib import Path
from datetime import datetime, timezone

import aiosqlite


DATABASE_PATH = Path(__file__).resolve().parent / "bot.db"

MAX_REQUESTS = 5
RATE_LIMIT_WINDOW = 10 * 60  # 10 minutes


async def init_db():
    async with aiosqlite.connect(DATABASE_PATH) as db:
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


async def get_user_settings(user_id: int):
    async with aiosqlite.connect(DATABASE_PATH) as db:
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
            "source_language": "en",
            "target_language": "fa",
        }


async def update_user_language(
    user_id: int,
    role: str,
    language_code: str,
):
    if role not in {"source", "target"}:
        raise ValueError("Invalid language role")

    column = f"{role}_language"

    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """
            INSERT INTO user_settings (user_id)
            VALUES (?)
            ON CONFLICT(user_id) DO NOTHING
            """,
            (user_id,),
        )

        await db.execute(
            f"""
            UPDATE user_settings
            SET {column} = ?
            WHERE user_id = ?
            """,
            (language_code, user_id),
        )

        await db.commit()



async def start_translation(
    user_id: int,
    source_language: str,
    target_language: str,
):
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW

    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")

        # Get subscription inside the same database connection
        cursor = await db.execute("""
            SELECT plan, expires_at
            FROM user_subscriptions
            WHERE user_id = ?
        """, (user_id,))

        subscription = await cursor.fetchone()

        plan = "free"

        if subscription:
            stored_plan, expires_at = subscription

            if stored_plan == "premium" and expires_at:
                expiration = datetime.fromisoformat(expires_at)

                if expiration > datetime.now(timezone.utc):
                    plan = "premium"
                else:
                    await db.execute("""
                        UPDATE user_subscriptions
                        SET plan = 'free',
                            expires_at = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE user_id = ?
                    """, (user_id,))

        max_requests = 30 if plan == "premium" else 5

        cursor = await db.execute("""
            SELECT COUNT(*), MIN(created_at)
            FROM translation_history
            WHERE user_id = ?
            AND status IN ('processing', 'completed')
            AND created_at >= ?
        """, (user_id, cutoff))

        count, oldest_request = await cursor.fetchone()

        if count >= max_requests:
            retry_after = max(
                1,
                int(oldest_request + RATE_LIMIT_WINDOW - now) + 1,
            )
            await db.rollback()
            return None, retry_after

        cursor = await db.execute("""
            INSERT INTO translation_history (
                user_id,
                source_language,
                target_language,
                status,
                created_at
            )
            VALUES (?, ?, ?, 'processing', ?)
        """, (
            user_id,
            source_language,
            target_language,
            now,
        ))

        translation_id = cursor.lastrowid
        await db.commit()

        return translation_id, 0


async def finish_translation(
    translation_id: int,
    user_id: int,
    recognized_text: str,
    translated_text: str,
):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """
            UPDATE translation_history
            SET status = 'completed',
                recognized_text = ?,
                translated_text = ?,
                completed_at = ?
            WHERE id = ? AND user_id = ?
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


async def fail_translation(
    translation_id: int,
    user_id: int,
    error_message: str,
):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """
            UPDATE translation_history
            SET status = 'failed',
                error_message = ?,
                completed_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                error_message[:500],
                time.time(),
                translation_id,
                user_id,
            ),
        )

        await db.commit()


async def get_translation_history(
    user_id: int,
    limit: int = 5,
):
    limit = max(1, min(limit, 10))

    async with aiosqlite.connect(DATABASE_PATH) as db:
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
            LIMIT ?
            """,
            (user_id, limit),
        )

        rows = await cursor.fetchall()

        return [dict(row) for row in rows]
    

from datetime import datetime, timedelta, timezone


async def get_user_subscription(user_id: int):
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row

        await db.execute("""
            INSERT OR IGNORE INTO user_subscriptions (user_id)
            VALUES (?)
        """, (user_id,))

        await db.commit()

        cursor = await db.execute("""
            SELECT plan, expires_at
            FROM user_subscriptions
            WHERE user_id = ?
        """, (user_id,))

        row = await cursor.fetchone()

        plan = row["plan"]
        expires_at = row["expires_at"]

        if plan == "premium" and expires_at:
            expiration = datetime.fromisoformat(expires_at)

            if expiration <= datetime.now(timezone.utc):
                await db.execute("""
                    UPDATE user_subscriptions
                    SET plan = 'free', expires_at = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ?
                """, (user_id,))
                await db.commit()

                plan = "free"
                expires_at = None

        return {
            "plan": plan,
            "expires_at": expires_at
        }


async def set_user_subscription(
    user_id: int,
    plan: str,
    days: int = 30
):
    if plan not in ("free", "premium"):
        raise ValueError("Invalid subscription plan")

    expires_at = None

    if plan == "premium":
        expires_at = (
            datetime.now(timezone.utc) + timedelta(days=days)
        ).isoformat()

    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("""
            INSERT INTO user_subscriptions
                (user_id, plan, expires_at, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                plan = excluded.plan,
                expires_at = excluded.expires_at,
                updated_at = CURRENT_TIMESTAMP
        """, (user_id, plan, expires_at))

        await db.commit()
        

async def get_user_plan_status(user_id: int):
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW

    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute("""
            SELECT plan, expires_at
            FROM user_subscriptions
            WHERE user_id = ?
        """, (user_id,))

        subscription = await cursor.fetchone()

        plan = "free"
        expires_at = None

        if subscription:
            plan = subscription["plan"]
            expires_at = subscription["expires_at"]

        if plan == "premium" and expires_at:
            expiration = datetime.fromisoformat(expires_at)

            if expiration <= datetime.now(timezone.utc):
                plan = "free"
                expires_at = None

                await db.execute("""
                    UPDATE user_subscriptions
                    SET plan = 'free',
                        expires_at = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ?
                """, (user_id,))

                await db.commit()

        max_requests = 30 if plan == "premium" else 5

        cursor = await db.execute("""
            SELECT COUNT(*)
            FROM translation_history
            WHERE user_id = ?
            AND status IN ('processing', 'completed')
            AND created_at >= ?
        """, (user_id, cutoff))

        used_requests = (await cursor.fetchone())[0]

        return {
            "plan": plan,
            "expires_at": expires_at,
            "used_requests": used_requests,
            "max_requests": max_requests,
            "remaining_requests": max(
                0, max_requests - used_requests
            ),
        }