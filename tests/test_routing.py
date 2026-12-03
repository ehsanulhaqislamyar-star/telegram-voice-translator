from types import SimpleNamespace

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Update

import database
from handlers import admin, fallback, history, languages, menu, results, voice
from services import audio

USER = 5


@pytest.fixture(scope="module")
def dispatcher():
    # Routers can only be attached to one dispatcher, so build it once.
    dp = Dispatcher()
    for router in (
        menu.router,
        languages.router,
        history.router,
        results.router,
        voice.router,
        admin.router,
        fallback.router,
    ):
        dp.include_router(router)
    return dp


@pytest.fixture
async def sent(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "test.db")
    monkeypatch.setattr(audio, "DOWNLOAD_DIR", tmp_path / "downloads")
    await database.init_db()

    async def no_catalog():
        raise RuntimeError

    monkeypatch.setattr("services.languages.get_supported_languages", no_catalog)

    calls = []

    async def fake_call(self, method, request_timeout=None):
        calls.append(method)
        return SimpleNamespace(message_id=900 + len(calls), chat=SimpleNamespace(id=USER))

    monkeypatch.setattr(Bot, "__call__", fake_call)
    return calls


def kinds(calls):
    return [type(call).__name__ for call in calls]


def message_payload(chat_type="private", **fields):
    payload = {
        "message_id": 7,
        "date": 1_700_000_000,
        "chat": {"id": USER, "type": chat_type},
        "from": {"id": USER, "is_bot": False, "first_name": "T"},
    }
    payload.update(fields)
    return payload


def command(text):
    return message_payload(
        text=text, entities=[{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    )


async def feed(dispatcher, *, message=None, callback_data=None):
    bot = Bot(token="123456:test-token")
    try:
        if callback_data is not None:
            update = {
                "update_id": 1,
                "callback_query": {
                    "id": "1",
                    "from": {"id": USER, "is_bot": False, "first_name": "T"},
                    "chat_instance": "x",
                    "data": callback_data,
                    "message": message_payload(text="old"),
                },
            }
        else:
            update = {"update_id": 1, "message": message}

        await dispatcher.feed_update(bot, Update.model_validate(update, context={"bot": bot}))
    finally:
        await bot.session.close()


async def test_start_opens_the_dashboard_and_removes_the_command(dispatcher, sent):
    await feed(dispatcher, message=command("/start"))

    assert kinds(sent) == ["DeleteMessage", "SendMessage"]
    dashboard = sent[1]
    assert "Voice2Voice Translator" in dashboard.text
    assert "🇮🇷 Persian ➔ 🇺🇸 English" in dashboard.text or "➔" in dashboard.text
    labels = [button.text for row in dashboard.reply_markup.inline_keyboard for button in row]
    assert labels == ["🎙️ Translate Audio", "🌐 Languages", "📜 History", "📊 My Plan", "❓ Help"]


async def test_menu_buttons_answer_first_then_edit_in_place(dispatcher, sent):
    await feed(dispatcher, callback_data="m:help")

    assert kinds(sent) == ["AnswerCallbackQuery", "EditMessageText"]
    assert "supported" in sent[1].text.lower() and "12 MB" in sent[1].text and "60 seconds" in sent[1].text


@pytest.mark.parametrize("action", ["translate", "languages", "history", "plan", "home"])
async def test_every_menu_entry_opens_its_screen(dispatcher, sent, action):
    await feed(dispatcher, callback_data=f"m:{action}")

    assert kinds(sent)[:2] == ["AnswerCallbackQuery", "EditMessageText"]
    assert "Back to Menu" in str(sent[1].reply_markup) or action == "home"


async def test_plain_text_gets_a_helpful_card_with_menu_buttons(dispatcher, sent):
    await feed(dispatcher, message=message_payload(text="hello"))

    assert kinds(sent) == ["SendMessage"]
    assert "Send me a voice note" in sent[0].text


async def test_unsupported_document_gets_an_error_card(dispatcher, sent):
    document = {
        "file_id": "d",
        "file_unique_id": "u",
        "file_name": "notes.pdf",
        "mime_type": "application/pdf",
    }

    await feed(dispatcher, message=message_payload(document=document))

    assert "Unsupported file type" in sent[0].text
    assert "Try Again" in str(sent[0].reply_markup)


async def test_video_note_gets_an_error_card(dispatcher, sent):
    await feed(
        dispatcher,
        message=message_payload(
            video_note={"file_id": "v", "file_unique_id": "u", "length": 240, "duration": 3}
        ),
    )

    assert "Unsupported file type" in sent[0].text


async def test_too_long_voice_gets_an_error_card(dispatcher, sent):
    await feed(
        dispatcher, message=message_payload(voice={"file_id": "v", "file_unique_id": "u", "duration": 61})
    )

    assert "too long" in sent[0].text and "60 seconds" in sent[0].text


async def test_unknown_command_and_group_messages_are_ignored(dispatcher, sent):
    await feed(dispatcher, message=command("/nope"))
    await feed(dispatcher, message=message_payload(chat_type="group", text="hi"))

    assert sent == []


async def test_old_buttons_stop_the_spinner_politely(dispatcher, sent):
    await feed(dispatcher, callback_data="select_source")

    assert kinds(sent) == ["AnswerCallbackQuery"]
    assert "expired" in sent[0].text


async def test_search_flow_picks_a_unique_match_immediately(dispatcher, sent):
    await feed(dispatcher, callback_data="l:search:target::0:0:m")
    assert "Search language" in sent[1].text and kinds(sent)[0] == "AnswerCallbackQuery"

    sent.clear()
    await feed(dispatcher, message=message_payload(text="Ger"))

    assert (await database.get_user_settings(USER))["target_language"] == "de"
    assert kinds(sent)[0] == "DeleteMessage"  # the typed query is removed from the chat
    assert "EditMessageText" in kinds(sent)

    sent.clear()
    await feed(dispatcher, message=message_payload(text="hello"))  # state is cleared -> normal fallback
    assert "Send me a voice note" in sent[0].text


async def test_search_with_several_matches_lists_them(dispatcher, sent):
    await feed(dispatcher, callback_data="l:search:source::0:0:m")
    sent.clear()

    await feed(dispatcher, message=message_payload(text="in"))

    edit = next(call for call in sent if type(call).__name__ == "EditMessageText")
    assert "matches for" in edit.text
    assert "Cancel" in str(edit.reply_markup)

    await feed(dispatcher, callback_data="l:cancel:source::0:0:m")


async def test_picking_the_other_sides_language_swaps_instead_of_duplicating(dispatcher, sent):
    await feed(dispatcher, callback_data="l:pick:target:en:0:0:m")  # default is en -> fa

    assert await database.get_user_settings(USER) == {"source_language": "fa", "target_language": "en"}


async def test_swap_button_on_the_translate_prompt(dispatcher, sent):
    await database.update_user_language(USER, "target", "de")

    await feed(dispatcher, callback_data="l:swap:source::0:0:t")

    assert await database.get_user_settings(USER) == {"source_language": "de", "target_language": "en"}
    assert kinds(sent) == ["AnswerCallbackQuery", "EditMessageText"]


async def test_stats_is_admin_only(dispatcher, sent, monkeypatch):
    await feed(dispatcher, message=command("/stats"))
    assert sent == []  # silently ignored for everyone else

    async def healthy():
        return {"ok": True, "latency_ms": 42, "languages": 20}

    monkeypatch.setattr(admin, "ADMIN_IDS", {USER})
    monkeypatch.setattr(admin, "check_api_health", healthy)

    await feed(dispatcher, message=command("/stats"))

    panel = [call for call in sent if type(call).__name__ == "SendMessage"][0]
    assert "Admin Dashboard" in panel.text and "🟢 Online · 42 ms · 20 languages" in panel.text
    assert "Refresh" in str(panel.reply_markup)
