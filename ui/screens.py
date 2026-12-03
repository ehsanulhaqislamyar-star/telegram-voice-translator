"""Screen builders: each returns (html_text, keyboard) so handlers stay thin."""

import time
from datetime import UTC, datetime
from math import ceil

from aiogram.types import InlineKeyboardMarkup

from database import (
    count_translations,
    get_popular_languages,
    get_recent_languages,
    get_translation,
    get_translation_history,
    get_user_plan_status,
    get_user_settings,
)
from services.audio import find_saved_input, find_saved_output
from services.languages import get_catalog
from ui import keyboards, texts
from ui.helpers import lang_label, pair_label

Screen = tuple[str, InlineKeyboardMarkup]

POPULAR_FALLBACK = ["en", "es", "zh", "ar", "fa"]
POPULAR_TTL = 600
_popular_cache: dict[str, tuple[float, list[str]]] = {}


async def _languages(user_id: int) -> tuple[list[dict], dict, str]:
    catalog = await get_catalog()
    settings = await get_user_settings(user_id)
    pair = pair_label(catalog, settings["source_language"], settings["target_language"])

    return catalog, settings, pair


async def dashboard(user_id: int) -> Screen:
    _catalog, _settings, pair = await _languages(user_id)

    return texts.dashboard(pair), keyboards.main_menu()


async def translate_prompt(user_id: int) -> Screen:
    _catalog, _settings, pair = await _languages(user_id)

    return texts.translate_prompt(pair), keyboards.translate_prompt_kb()


async def languages_menu(user_id: int) -> Screen:
    catalog, settings, pair = await _languages(user_id)

    return texts.languages_menu(pair), keyboards.languages_menu_kb(
        lang_label(catalog, settings["source_language"]),
        lang_label(catalog, settings["target_language"]),
    )


def help_screen() -> Screen:
    return texts.help_text(), keyboards.help_kb()


async def plan(user_id: int) -> Screen:
    status = await get_user_plan_status(user_id)

    return texts.plan(status, datetime.now(UTC)), keyboards.plan_kb()


async def _popular(column: str) -> list[str]:
    cached = _popular_cache.get(column)

    if cached is not None and time.monotonic() - cached[0] < POPULAR_TTL:
        return cached[1]

    codes = await get_popular_languages(column, 3)
    _popular_cache[column] = (time.monotonic(), codes)

    return codes


async def _pinned(user_id: int, role: str, valid: set[str], exclude: set[str]) -> list[str]:
    """Quick-access languages: the user's recent ones, then the most popular, then sensible defaults."""
    column = "source" if role == "source" else "target"

    pinned: list[str] = []

    candidates = [*await get_recent_languages(user_id, column, 3), *await _popular(column), *POPULAR_FALLBACK]

    for code in candidates:
        if code in valid and code not in exclude and code not in pinned:
            pinned.append(code)

        if len(pinned) == 3:
            break

    return pinned


async def selector(user_id: int, role: str, page: int = 0, tid: int = 0, origin: str = "m") -> Screen | None:
    catalog = await get_catalog()
    valid = {item["code"] for item in catalog}

    exclude: set[str] = set()
    current: str | None = None

    if role == "retarget":
        record = await get_translation(user_id, tid)

        if record is None:
            return None

        exclude.add(record["source_language"])
    else:
        settings = await get_user_settings(user_id)
        current = settings["source_language"] if role == "source" else settings["target_language"]

    pinned = await _pinned(user_id, role, valid, exclude)

    keyboard = keyboards.selector_kb(
        catalog,
        pinned,
        current,
        role=role,
        page=page,
        tid=tid,
        origin=origin,
        exclude=tuple(exclude),
    )

    return texts.selector(role), keyboard


async def history_list(user_id: int, page: int = 0) -> Screen:
    total = await count_translations(user_id)

    if total == 0:
        return texts.history_empty(), keyboards.history_empty_kb()

    size = keyboards.HISTORY_PAGE_SIZE
    pages = ceil(total / size)
    page = min(max(page, 0), pages - 1)

    records = await get_translation_history(user_id, limit=size, offset=page * size)
    catalog = await get_catalog()

    return texts.history_list(page, pages, total), keyboards.history_kb(records, catalog, page, pages)


async def history_detail(user_id: int, tid: int, page: int = 0) -> Screen | None:
    record = await get_translation(user_id, tid)

    if record is None:
        return None

    catalog = await get_catalog()
    completed = record["status"] == "completed"

    can_replay = completed and await find_saved_output(tid) is not None
    can_retarget = completed and await find_saved_input(tid) is not None

    return texts.history_detail(record, catalog), keyboards.history_detail_kb(
        tid, page, can_replay=can_replay, can_retarget=can_retarget
    )


async def result_card(user_id: int, tid: int) -> Screen | None:
    record = await get_translation(user_id, tid)

    if record is None or record["status"] != "completed":
        return None

    catalog, _settings, pair = await _languages(user_id)

    return texts.result_card(record, catalog, next_pair=pair), keyboards.result_kb(tid)
