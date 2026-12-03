from datetime import UTC, datetime

import pytest

from handlers.languages import search_languages
from services.languages import KNOWN_LANGUAGES, flag_for, get_catalog
from tests.fakes import button_data, button_texts
from ui import keyboards, texts
from ui.callbacks import HistoryCB, LangCB, MenuCB, ResultCB
from ui.helpers import format_duration, lang_label, pair_label, usage_bar

CATALOG = [{"code": code, "name": name} for code, name, _flag in KNOWN_LANGUAGES]


def test_usage_bar_matches_the_spec_example():
    assert usage_bar(5, 10) == ("▰▰▰▰▰▱▱▱▱▱", 50)
    assert usage_bar(0, 5) == ("▱" * 10, 0)
    assert usage_bar(5, 5) == ("▰" * 10, 100)
    assert usage_bar(1, 30)[0].count("▰") == 1  # never looks empty while quota remains


def test_format_duration():
    assert format_duration(45) == "45s"
    assert format_duration(372) == "6m 12s"
    assert format_duration(7500) == "2h 05m"


def test_flags_and_labels():
    assert flag_for("zh-CN") == "🇨🇳"
    assert flag_for("xx", "German") == "🇩🇪"
    assert flag_for("xx") == "🌐"
    assert pair_label(CATALOG, "en", "de") == "🇺🇸 English ➔ 🇩🇪 German"
    assert lang_label(CATALOG, "ps") == "🇦🇫 Pashto"


async def test_catalog_falls_back_to_all_twenty_languages(monkeypatch):
    async def down():
        raise RuntimeError

    monkeypatch.setattr("services.languages.get_supported_languages", down)

    assert len(await get_catalog()) == 20


@pytest.mark.parametrize(
    ("query", "expected"),
    [("Ger", ["de"]), ("pers", ["fa"]), ("GERMAN", ["de"]), ("ar", ["ar"]), ("xyz", []), ("", [])],
)
def test_search_finds_languages_by_partial_name(query, expected):
    assert [item["code"] for item in search_languages(CATALOG, query)] == expected


def test_search_returns_several_matches_and_respects_exclusions():
    assert len(search_languages(CATALOG, "in")) > 1
    assert search_languages(CATALOG, "ger", exclude={"de"}) == []


def test_main_menu_has_the_five_entries():
    markup = keyboards.main_menu()

    assert button_texts(markup) == [
        "🎙️ Translate Audio",
        "🌐 Languages",
        "📜 History",
        "📊 My Plan",
        "❓ Help",
    ]
    assert [len(row) for row in markup.inline_keyboard] == [2, 2, 1]


def test_selector_pins_quick_picks_and_paginates_the_rest():
    first = keyboards.selector_kb(CATALOG, ["en", "fa", "es"], "en", role="target", page=0, tid=0, origin="m")
    second = keyboards.selector_kb(
        CATALOG, ["en", "fa", "es"], "en", role="target", page=1, tid=0, origin="m"
    )

    rows = first.inline_keyboard
    assert [button.text for button in rows[0]] == ["✓ 🇺🇸 English", "🇮🇷 Persian", "🇪🇸 Spanish"]
    assert all(len(row) == 2 for row in rows[1:6])  # 2-column grid, 10 languages on the first page
    assert "Next ➡️" in button_texts(first) and "⬅️ Prev" not in button_texts(first)
    assert "⬅️ Prev" in button_texts(second) and "Next ➡️" not in button_texts(second)
    assert "🔍 Search Language" in button_texts(first)

    pages_text = button_texts(first)[4:] + button_texts(second)[1:]
    assert sum("German" in text for text in pages_text) == 1  # non-pinned languages appear once
    assert (
        sum("English" in text for text in button_texts(first)[:1] + button_texts(second)[:1]) == 2
    )  # pinned on every page


def test_retarget_selector_hides_the_original_language():
    markup = keyboards.selector_kb(
        CATALOG, ["fa", "es", "zh"], None, role="retarget", page=0, tid=7, origin="r", exclude=("en",)
    )
    everything = button_texts(markup) + button_texts(
        keyboards.selector_kb(
            CATALOG, ["fa", "es", "zh"], None, role="retarget", page=1, tid=7, origin="r", exclude=("en",)
        )
    )

    assert not any("English" in text for text in everything)


def test_every_sub_menu_can_go_back_to_the_menu():
    menus = [
        keyboards.back_to_menu(),
        keyboards.translate_prompt_kb(),
        keyboards.languages_menu_kb("a", "b"),
        keyboards.help_kb(),
        keyboards.plan_kb(),
        keyboards.history_empty_kb(),
        keyboards.history_kb([], CATALOG, 0, 1),
        keyboards.history_detail_kb(1, 0, can_replay=True, can_retarget=True),
        keyboards.error_kb(None),
        keyboards.error_kb(3),
        keyboards.limit_kb(),
        keyboards.delivery_failed_kb(),
        keyboards.fallback_kb(),
        keyboards.search_prompt_kb("target", 0, "m"),
        keyboards.search_results_kb(CATALOG[:3], role="target", tid=0, origin="m"),
        keyboards.selector_kb(CATALOG, [], None, role="source", page=0, tid=0, origin="m"),
    ]

    for markup in menus:
        assert MenuCB(action="home").pack() in button_data(markup)


def test_all_callback_data_fits_telegrams_64_byte_limit():
    worst = [
        LangCB(action="page", role="retarget", code="zh-Hant", page=99, tid=9_999_999_999, origin="h"),
        LangCB(action="pick", role="retarget", code="zh-Hant", page=99, tid=9_999_999_999, origin="h"),
        ResultCB(action="retry", tid=9_999_999_999),
        HistoryCB(action="replay", tid=9_999_999_999, page=999),
    ]

    for data in worst:
        assert len(data.pack().encode()) <= 64


def test_history_list_buttons_open_items_and_page():
    records = [
        {
            "id": 5,
            "status": "completed",
            "source_language": "en",
            "target_language": "de",
            "recognized_text": "Hello, how are you doing today my friend?",
            "error_message": None,
            "created_at": 1_700_000_000,
        },
        {
            "id": 4,
            "status": "failed",
            "source_language": "en",
            "target_language": "fa",
            "recognized_text": None,
            "error_message": "Translation service unavailable",
            "created_at": 1_699_990_000,
        },
    ]

    markup = keyboards.history_kb(records, CATALOG, 0, 3)
    labels = button_texts(markup)

    assert labels[0].startswith("✅ 🇺🇸➔🇩🇪") and "…" in labels[0]
    assert labels[1].startswith("⚠️")
    assert "Next ➡️" in labels and "⬅️ Prev" not in labels
    assert HistoryCB(action="view", tid=5, page=0).pack() in button_data(markup)


def test_result_card_formats_blocks_and_escapes_html():
    record = {
        "source_language": "en",
        "target_language": "de",
        "recognized_text": "1 < 2 & 3",
        "translated_text": "Hallo",
    }

    card = texts.result_card(record, CATALOG, next_pair="🇩🇪 German ➔ 🇺🇸 English")

    assert card.startswith("<b>🇺🇸 English ➔ 🇩🇪 German</b>")
    assert "<blockquote>1 &lt; 2 &amp; 3</blockquote>" in card
    assert "<blockquote>Hallo</blockquote>" in card
    assert "Next recording: 🇩🇪 German ➔ 🇺🇸 English" in card


def test_long_texts_are_clipped_and_expandable():
    record = {
        "source_language": "en",
        "target_language": "de",
        "recognized_text": "x" * 3000,
        "translated_text": "y",
    }

    card = texts.result_card(record, CATALOG)

    assert "<blockquote expandable>" in card and len(card) < 2000


def test_progress_steps_use_the_specified_wording():
    pair = "A ➔ B"

    assert "⏳ <b>[1/4] Downloading audio...</b>" in texts.progress(1, pair)
    assert "🎧 <b>[2/4] Transcribing speech...</b>" in texts.progress(2, pair)
    assert "🌐 <b>[3/4] Translating text...</b>" in texts.progress(3, pair)
    assert "🔊 <b>[4/4] Generating voice output...</b>" in texts.progress(4, pair)


def test_plan_card_shows_bar_and_percentage():
    status = {
        "plan": "free",
        "expires_at": None,
        "used_requests": 3,
        "max_requests": 5,
        "remaining_requests": 2,
        "resets_in": 372,
    }

    card = texts.plan(status, datetime(2026, 12, 2, 10, 0, 0, tzinfo=UTC))

    assert "▰▰▰▰▱▱▱▱▱▱" in card and "40% remaining" in card
    assert "3 of 5 used" in card and "6m 12s" in card
    assert "Refresh" in button_texts(keyboards.plan_kb())[0]


def test_every_error_card_is_friendly_and_has_a_title():
    for kind in texts.ERRORS:
        card = texts.error_card(kind)

        assert "<b>" in card
        assert "Traceback" not in card and "Error" not in texts.error_summary(kind)
