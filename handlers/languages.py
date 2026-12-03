import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database import (
    get_translation,
    get_user_settings,
    swap_user_languages,
    update_user_language,
)
from handlers.voice import run_exclusive, translate_job
from services.audio import find_saved_input
from services.languages import get_catalog
from ui import keyboards, screens, texts
from ui.callbacks import LangCB
from ui.helpers import ack, delete_user_message, ref_of, safe_edit, show
from ui.states import LanguageSearch

router = Router()
logger = logging.getLogger(__name__)


def search_languages(catalog: list[dict], query: str, exclude: set[str] | None = None) -> list[dict]:
    """Languages whose name starts with / contains the query (or whose code equals it)."""
    needle = query.strip().lower()
    exclude = exclude or set()

    if not needle:
        return []

    available = [item for item in catalog if item["code"] not in exclude]

    starts = [
        item
        for item in available
        if item["name"].lower().startswith(needle) or item["code"].lower() == needle
    ]
    contains = [item for item in available if needle in item["name"].lower() and item not in starts]

    return starts + contains


async def _origin_screen(user_id: int, tid: int, origin: str, role: str) -> screens.Screen:
    """The screen a selector was opened from (used when picking is done or cancelled)."""
    screen = None

    if origin == "r":
        screen = await screens.result_card(user_id, tid)
    elif origin == "h":
        screen = await screens.history_detail(user_id, tid)
    elif origin == "t":
        screen = await screens.translate_prompt(user_id)

    return screen or await screens.languages_menu(user_id)


async def _edit(bot: Bot, chat_id: int, message_id: int | None, screen: screens.Screen) -> None:
    if message_id is not None:
        await safe_edit(bot, chat_id, message_id, *screen)


# ---------------------------------------------------------------------------
# Selector: open / paginate / pick
# ---------------------------------------------------------------------------
@router.callback_query(LangCB.filter(F.action.in_({"open", "page"})))
async def open_selector(callback: CallbackQuery, callback_data: LangCB, bot: Bot, state: FSMContext):
    await state.clear()

    screen = await screens.selector(
        callback.from_user.id,
        callback_data.role,
        page=callback_data.page,
        tid=callback_data.tid,
        origin=callback_data.origin,
    )

    if screen is None:
        await ack(callback, texts.TOAST_GONE, alert=True)
        return

    await ack(callback)
    await show(bot, callback, *screen)


async def handle_pick(
    bot: Bot,
    *,
    user_id: int,
    chat_id: int,
    message_id: int | None,
    role: str,
    code: str,
    tid: int,
    origin: str,
) -> str | None:
    """Apply a picked language. Returns an error message to show, or None when it worked."""
    catalog = await get_catalog()

    if code not in {item["code"] for item in catalog}:
        return texts.TOAST_UNSUPPORTED

    if role in ("source", "target"):
        settings = await get_user_settings(user_id)
        other = settings["target_language"] if role == "source" else settings["source_language"]

        if code == other:
            # Picking the language that's already on the other side simply swaps them.
            await swap_user_languages(user_id)
        else:
            await update_user_language(user_id=user_id, role=role, language_code=code)

        screen = await (
            screens.translate_prompt(user_id) if origin == "t" else screens.languages_menu(user_id)
        )
        await _edit(bot, chat_id, message_id, screen)

        return None

    # role == "retarget": translate the saved recording into the newly picked language
    record = await get_translation(user_id, tid)
    saved = await find_saved_input(tid)

    if record is None or saved is None:
        return texts.TOAST_EXPIRED

    if code == record["source_language"]:
        return texts.TOAST_SAME_LANGUAGE

    await _edit(bot, chat_id, message_id, await _origin_screen(user_id, tid, origin, role))

    await run_exclusive(
        bot,
        chat_id,
        user_id,
        lambda: translate_job(
            bot=bot,
            chat_id=chat_id,
            user_id=user_id,
            source=record["source_language"],
            target=code,
            saved_input=saved,
        ),
    )

    return None


@router.callback_query(LangCB.filter(F.action == "pick"))
async def pick_language(callback: CallbackQuery, callback_data: LangCB, bot: Bot, state: FSMContext):
    chat_id, message_id = ref_of(callback)

    # Quick checks first so a problem can be shown as an alert; the spinner stops either way.
    if callback_data.role == "retarget":
        record = await get_translation(callback.from_user.id, callback_data.tid)

        if record is not None and callback_data.code == record["source_language"]:
            await ack(callback, texts.TOAST_SAME_LANGUAGE, alert=True)
            return

        if record is None or await find_saved_input(callback_data.tid) is None:
            await ack(callback, texts.TOAST_EXPIRED, alert=True)
            return

    await ack(callback)
    await state.clear()

    error = await handle_pick(
        bot,
        user_id=callback.from_user.id,
        chat_id=chat_id,
        message_id=message_id,
        role=callback_data.role,
        code=callback_data.code,
        tid=callback_data.tid,
        origin=callback_data.origin,
    )

    if error:
        await bot.send_message(chat_id, error)


# ---------------------------------------------------------------------------
# Swap (languages menu and translate prompt)
# ---------------------------------------------------------------------------
@router.callback_query(LangCB.filter(F.action == "swap"))
async def swap_languages(callback: CallbackQuery, callback_data: LangCB, bot: Bot):
    await ack(callback)

    user_id = callback.from_user.id

    await swap_user_languages(user_id)

    if callback_data.origin == "t":
        screen = await screens.translate_prompt(user_id)
    else:
        screen = await screens.languages_menu(user_id)

    await show(bot, callback, *screen)


# ---------------------------------------------------------------------------
# Inline search (FSM)
# ---------------------------------------------------------------------------
@router.callback_query(LangCB.filter(F.action == "search"))
async def start_search(callback: CallbackQuery, callback_data: LangCB, bot: Bot, state: FSMContext):
    await ack(callback)

    chat_id, message_id = ref_of(callback)

    panel_id = await show(
        bot,
        callback,
        texts.search_prompt(callback_data.role),
        keyboards.search_prompt_kb(callback_data.role, callback_data.tid, callback_data.origin),
    )

    await state.set_state(LanguageSearch.waiting_query)
    await state.update_data(
        role=callback_data.role,
        tid=callback_data.tid,
        origin=callback_data.origin,
        chat_id=chat_id,
        panel_id=panel_id or message_id,
    )


@router.callback_query(LangCB.filter(F.action == "cancel"))
async def cancel_search(callback: CallbackQuery, callback_data: LangCB, bot: Bot, state: FSMContext):
    await ack(callback)
    await state.clear()

    screen = await screens.selector(
        callback.from_user.id,
        callback_data.role,
        tid=callback_data.tid,
        origin=callback_data.origin,
    )

    if screen is not None:
        await show(bot, callback, *screen)


@router.message(LanguageSearch.waiting_query, F.text, ~F.text.startswith("/"))
async def search_query(message: Message, bot: Bot, state: FSMContext):
    data = await state.get_data()

    role = data.get("role", "target")
    tid = data.get("tid", 0)
    origin = data.get("origin", "m")
    chat_id = data.get("chat_id", message.chat.id)
    panel_id = data.get("panel_id")
    user_id = message.from_user.id

    await delete_user_message(message)

    query = message.text.strip()[:40]
    catalog = await get_catalog()

    exclude: set[str] = set()

    if role == "retarget":
        record = await get_translation(user_id, tid)

        if record is not None:
            exclude.add(record["source_language"])

    matches = search_languages(catalog, query, exclude)

    if len(matches) == 1:
        error = await handle_pick(
            bot,
            user_id=user_id,
            chat_id=chat_id,
            message_id=panel_id,
            role=role,
            code=matches[0]["code"],
            tid=tid,
            origin=origin,
        )

        if error is None:
            await state.clear()
            return

        text, keyboard = texts.search_notice(error), keyboards.search_prompt_kb(role, tid, origin)
    elif matches:
        text = texts.search_results(query, len(matches))
        keyboard = keyboards.search_results_kb(matches, role=role, tid=tid, origin=origin)
    else:
        text, keyboard = texts.search_empty(query), keyboards.search_prompt_kb(role, tid, origin)

    await _edit(bot, chat_id, panel_id, (text, keyboard))
