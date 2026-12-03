import sqlite3
import time

import pytest

import database
from config import BURST_MAX_REQUESTS, BURST_WINDOW, FREE_LIMIT


@pytest.fixture
async def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    await database.init_db()
    return path


def _snapshot(path):
    with sqlite3.connect(path) as conn:
        schema = conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
        history = conn.execute("SELECT * FROM translation_history ORDER BY id").fetchall()
        settings = conn.execute("SELECT * FROM user_settings ORDER BY user_id").fetchall()
        return schema, history, settings


async def test_init_db_keeps_existing_data_and_schema(db_path):
    await database.update_user_language(7, "target", "de")
    translation_id, _ = await database.start_translation(7, "en", "de")
    await database.finish_translation(translation_id, 7, "hello", "hallo")

    before = _snapshot(db_path)
    await database.init_db()  # runs again on the existing database (every restart)
    after = _snapshot(db_path)

    assert before == after
    assert after[1][0][5] == "hello"  # the saved text is still there


async def test_database_file_settings_are_not_changed(db_path):
    await database.start_translation(1, "en", "fa")

    with sqlite3.connect(db_path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"  # not WAL


async def test_free_user_is_limited(db_path):
    for _ in range(FREE_LIMIT):
        translation_id, retry_after = await database.start_translation(1, "en", "fa")
        assert translation_id is not None
        assert retry_after == 0

    translation_id, retry_after = await database.start_translation(1, "en", "fa")

    assert translation_id is None
    assert retry_after > 0


async def test_failed_requests_do_not_use_quota(db_path):
    for _ in range(FREE_LIMIT):
        translation_id, _ = await database.start_translation(1, "en", "fa")
        await database.fail_translation(translation_id, 1, "boom")

    translation_id, _ = await database.start_translation(1, "en", "fa")

    assert translation_id is not None


async def test_burst_limit_counts_every_attempt(db_path):
    await database.set_user_subscription(1, "premium", days=30)

    for _ in range(BURST_MAX_REQUESTS):
        translation_id, _ = await database.start_translation(1, "en", "fa")
        assert translation_id is not None
        await database.fail_translation(translation_id, 1, "garbage audio")

    translation_id, retry_after = await database.start_translation(1, "en", "fa")

    assert translation_id is None
    assert 1 <= retry_after <= BURST_WINDOW + 1


async def test_completed_row_is_never_overwritten_by_failure(db_path):
    translation_id, _ = await database.start_translation(1, "en", "fa")

    assert await database.finish_translation(translation_id, 1, "a", "b") is True
    assert await database.fail_translation(translation_id, 1, "late error") is False

    history = await database.get_translation_history(1)

    assert history[0]["status"] == "completed"
    assert history[0]["error_message"] is None


async def test_expired_premium_is_downgraded(db_path):
    await database.set_user_subscription(5, "premium", days=30)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE user_subscriptions SET expires_at = ? WHERE user_id = ?",
            ("2000-01-01T00:00:00+00:00", 5),
        )

    status = await database.get_user_plan_status(5)

    assert status["plan"] == "free"
    assert status["expires_at"] is None
    assert status["max_requests"] == FREE_LIMIT


async def test_active_premium_gets_premium_limit(db_path):
    await database.set_user_subscription(5, "premium", days=30)

    status = await database.get_user_plan_status(5)

    assert status["plan"] == "premium"
    assert status["max_requests"] > FREE_LIMIT


async def test_update_language_rejects_unknown_role(db_path):
    with pytest.raises(ValueError):
        await database.update_user_language(1, "name; DROP TABLE user_settings", "en")

    await database.update_user_language(1, "source", "tr")

    assert (await database.get_user_settings(1))["source_language"] == "tr"


async def test_opt_in_text_removal_keeps_rows(db_path):
    translation_id, _ = await database.start_translation(1, "en", "fa")
    await database.finish_translation(translation_id, 1, "secret", "راز")

    assert await database.purge_old_texts(days=1) == 0  # nothing is older than a day

    assert await database.delete_user_texts(1) == 1

    history = await database.get_translation_history(1)

    assert len(history) == 1  # the row (and quota record) stays
    assert history[0]["recognized_text"] is None
    assert history[0]["created_at"] <= time.time()


async def test_ui_helpers_are_read_only_and_scoped_to_the_user(db_path):
    first, _ = await database.start_translation(1, "en", "de")
    await database.finish_translation(first, 1, "hello", "hallo")
    other, _ = await database.start_translation(2, "fa", "en")

    assert (await database.get_translation(1, first))["translated_text"] == "hallo"
    assert await database.get_translation(1, other) is None  # someone else's row is invisible
    assert await database.count_translations(1) == 1
    assert await database.get_recent_languages(1, "target") == ["de"]
    assert await database.get_popular_languages("target") == ["de"]

    with pytest.raises(ValueError):
        await database.get_recent_languages(1, "x; DROP TABLE user_settings")


async def test_history_pagination_offset(db_path):
    for _ in range(3):
        await database.start_translation(1, "en", "de")
        await database.fail_translation(1, 1, "x")

    page = await database.get_translation_history(1, limit=2, offset=2)

    assert len(page) == 1


async def test_swap_user_languages(db_path):
    await database.update_user_language(1, "source", "fa")  # defaults: target fa -> now fa/fa? keep explicit
    await database.update_user_language(1, "target", "de")

    assert await database.swap_user_languages(1) == ("de", "fa")
    assert await database.get_user_settings(1) == {"source_language": "de", "target_language": "fa"}


async def test_swap_creates_default_settings_for_new_user(db_path):
    assert await database.swap_user_languages(9) == ("fa", "en")


async def test_plan_status_reports_when_quota_frees_up(db_path):
    assert (await database.get_user_plan_status(1))["resets_in"] == 0

    await database.start_translation(1, "en", "fa")
    status = await database.get_user_plan_status(1)

    assert status["used_requests"] == 1
    assert 0 < status["resets_in"] <= 601


async def test_admin_stats(db_path):
    done, _ = await database.start_translation(1, "en", "de")
    await database.finish_translation(done, 1, "a", "b")
    failed, _ = await database.start_translation(2, "en", "fa")
    await database.fail_translation(failed, 2, "x")
    await database.set_user_subscription(3, "premium", days=5)

    stats = await database.get_admin_stats()

    assert stats["users"] == 3
    assert stats["active_24h"] == 2
    assert (stats["total"], stats["completed"], stats["failed"]) == (2, 1, 1)
    assert stats["premium"] == 1
    assert stats["pairs"] == [("en", "de", 1)]
