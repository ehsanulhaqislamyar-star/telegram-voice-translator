import asyncio
from types import SimpleNamespace

import httpx
import pytest
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.methods import GetMe

import database
from handlers import languages, voice
from services import audio
from tests.fakes import FakeBot, button_texts

USER = 1


@pytest.fixture
async def env(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "test.db")
    monkeypatch.setattr(voice, "DOWNLOAD_DIR", tmp_path / "downloads")
    monkeypatch.setattr(audio, "DOWNLOAD_DIR", tmp_path / "downloads")
    monkeypatch.setattr(audio, "FFMPEG", None)
    monkeypatch.setattr(voice, "PROGRESS_STAGE_DELAY", 0.01)
    (tmp_path / "downloads").mkdir()
    await database.init_db()
    voice.IN_FLIGHT.clear()

    async def no_catalog():
        raise RuntimeError

    monkeypatch.setattr("services.languages.get_supported_languages", no_catalog)

    calls = []

    async def fake_process(file_path, source_language, target_language, translation_id=0, on_stage=None):
        calls.append((file_path, source_language, target_language))
        await asyncio.sleep(0.05)
        if on_stage:
            await on_stage("generating")
        output = tmp_path / "downloads" / f"{translation_id}_out_test.mp3"
        output.write_bytes(b"mp3")
        return {"recognized_text": "hello", "translated_text": "hallo", "audio_path": str(output)}

    monkeypatch.setattr(voice, "process_voice", fake_process)
    return SimpleNamespace(path=tmp_path, calls=calls)


async def run(bot, **overrides):
    args = {
        "bot": bot,
        "chat_id": 5,
        "user_id": USER,
        "source": "en",
        "target": "de",
        "upload": voice.Upload(file_id="abc", ext="ogg"),
    }
    args.update(overrides)
    await voice.translate_job(**args)


async def last_row():
    return (await database.get_translation_history(USER))[0]


async def test_success_shows_live_progress_then_cleans_up(env):
    bot = FakeBot()

    await run(bot)

    progress_texts = [text for _id, text in bot.edits]
    assert any("[3/4]" in text for text in progress_texts)
    assert "[4/4]" in progress_texts[-1]

    assert (await last_row())["status"] == "completed"
    assert [kind for kind, _t, _m in bot.sent] == ["message", "voice", "message"]  # progress, voice, card

    status_id = 101
    assert status_id in bot.deleted  # the progress message is removed at the end

    card_text, card_markup = bot.sent[2][1], bot.sent[2][2]
    assert "🇺🇸 English ➔ 🇩🇪 German" in card_text
    assert "hello" in card_text and "hallo" in card_text
    assert button_texts(card_markup) == [
        "🔁 Translate to Another Language",
        "⇄ Swap Languages",
        "🏠 Main Menu",
    ]


async def test_recording_and_audio_are_saved_with_the_translation_id(env):
    await run(FakeBot())

    names = sorted(path.name for path in (env.path / "downloads").iterdir())

    assert any(name.startswith("1_in_") and name.endswith(".ogg") for name in names)
    assert "1_out_test.mp3" in names


async def test_delivery_failure_keeps_the_completed_row(env):
    bot = FakeBot()
    bot.fail_voice = TelegramAPIError(method=GetMe(), message="boom")

    await run(bot)

    row = await last_row()
    assert row["status"] == "completed"
    assert row["error_message"] is None
    assert "couldn't send it" in bot.edits[-1][1]


async def test_backend_outage_shows_retryable_error_card(env, monkeypatch):
    async def broken(**kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(voice, "process_voice", broken)
    bot = FakeBot()

    await run(bot)

    row = await last_row()
    assert row["status"] == "failed"
    assert row["error_message"] == "Translation service unavailable"
    assert "Translation service unavailable" in bot.edits[-1][1]
    assert env.calls == [] and voice.IN_FLIGHT == set()


async def test_unreadable_audio_is_not_offered_a_blind_retry(env, monkeypatch):
    request = httpx.Request("POST", "http://localhost:8000/api/translate")

    async def rejected(**kwargs):
        raise httpx.HTTPStatusError("bad", request=request, response=httpx.Response(400, request=request))

    monkeypatch.setattr(voice, "process_voice", rejected)
    bot = FakeBot()

    await run(bot)

    assert "We couldn't read that audio" in bot.edits[-1][1]


async def test_rate_limit_shows_limit_card(env):
    for _ in range(5):
        await run(FakeBot())
        await asyncio.sleep(0)

    bot = FakeBot()
    await run(bot)

    assert "You've reached your limit" in bot.texts()[0]


async def test_flood_control_is_retried(env, monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr("ui.helpers.asyncio.sleep", no_sleep)
    bot = FakeBot()
    bot.fail_voice = TelegramRetryAfter(method=GetMe(), message="flood", retry_after=1)

    await run(bot)

    assert "voice" in [kind for kind, _t, _m in bot.sent]
    assert (await last_row())["status"] == "completed"


async def test_retarget_reuses_the_saved_recording(env):
    await run(FakeBot())
    bot = FakeBot()

    error = await languages.handle_pick(
        bot,
        user_id=USER,
        chat_id=5,
        message_id=77,
        role="retarget",
        code="fr",
        tid=1,
        origin="r",
    )

    assert error is None
    first, second = env.calls
    assert first[0] == second[0]  # the very same saved file was sent again
    assert second[1:] == ("en", "fr")
    assert (await database.get_translation(USER, 2))["target_language"] == "fr"
    assert any(message_id == 77 for message_id, _text in bot.edits)  # picker turned back into the card


async def test_retarget_to_the_original_language_is_refused(env):
    await run(FakeBot())

    error = await languages.handle_pick(
        FakeBot(), user_id=USER, chat_id=5, message_id=77, role="retarget", code="en", tid=1, origin="r"
    )

    assert "different" in error


async def test_retarget_without_saved_recording_explains_it(env):
    error = await languages.handle_pick(
        FakeBot(), user_id=USER, chat_id=5, message_id=77, role="retarget", code="fr", tid=99, origin="r"
    )

    assert "no longer available" in error


async def test_busy_user_gets_a_friendly_card(env):
    voice.IN_FLIGHT.add(USER)
    bot = FakeBot()

    started = await voice.run_exclusive(bot, 5, USER, lambda: run(bot))

    assert started is False
    assert "One at a time" in bot.texts()[0]
    assert await database.get_translation_history(USER) == []


def message(**fields):
    base = {"voice": None, "audio": None, "document": None}
    base.update(fields)
    return SimpleNamespace(**base)


@pytest.mark.parametrize(
    ("fields", "kind"),
    [
        ({"voice": SimpleNamespace(file_id="a", file_size=100, duration=61)}, "too_long"),
        ({"voice": SimpleNamespace(file_id="a", file_size=13 * 1024 * 1024, duration=5)}, "too_large"),
        (
            {
                "document": SimpleNamespace(
                    file_id="a", file_name="a.pdf", mime_type="application/pdf", file_size=5
                )
            },
            "unsupported",
        ),
        ({}, "unsupported"),
    ],
)
def test_extract_upload_rejects_bad_media(fields, kind):
    with pytest.raises(audio.MediaError) as error:
        voice.extract_upload(message(**fields))

    assert error.value.kind == kind


def test_extract_upload_accepts_voice_audio_and_audio_documents():
    ok_voice = voice.extract_upload(message(voice=SimpleNamespace(file_id="v", file_size=10, duration=5)))
    ok_audio = voice.extract_upload(
        message(
            audio=SimpleNamespace(
                file_id="a", file_name="x.m4a", mime_type="audio/mp4", file_size=10, duration=30
            )
        )
    )
    ok_doc = voice.extract_upload(
        message(
            document=SimpleNamespace(file_id="d", file_name="clip.wav", mime_type="audio/x-wav", file_size=10)
        )
    )

    assert (ok_voice.ext, ok_audio.ext, ok_doc.ext) == ("ogg", "m4a", "wav")


def test_classify_errors():
    assert voice.classify(httpx.ReadTimeout("slow")) == "timeout"
    assert voice.classify(TelegramAPIError(method=GetMe(), message="x")) == "telegram"
    assert voice.classify(ValueError("x")) == "generic"
