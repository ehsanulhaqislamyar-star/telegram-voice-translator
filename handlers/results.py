from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, Message

from database import get_translation, swap_user_languages
from handlers.voice import run_exclusive, translate_job
from services.audio import find_saved_input
from services.languages import get_catalog
from ui import keyboards, screens, texts
from ui.callbacks import ResultCB
from ui.helpers import ack, pair_label, ref_of, safe_delete, safe_edit

router = Router()


@router.callback_query(ResultCB.filter(F.action == "card"))
async def show_card(callback: CallbackQuery, callback_data: ResultCB, bot: Bot):
    await ack(callback)

    screen = await screens.result_card(callback.from_user.id, callback_data.tid)
    chat_id, message_id = ref_of(callback)

    if screen is not None and message_id is not None:
        await safe_edit(bot, chat_id, message_id, *screen)


@router.callback_query(ResultCB.filter(F.action == "swap"))
async def swap_languages(callback: CallbackQuery, callback_data: ResultCB, bot: Bot):
    await ack(callback)

    user_id = callback.from_user.id
    record = await get_translation(user_id, callback_data.tid)

    if record is None or record["status"] != "completed":
        return

    source, target = await swap_user_languages(user_id)
    catalog = await get_catalog()

    # The card shows the swapped pair as "Next recording", so the change is visible right away.
    card = texts.result_card(record, catalog, next_pair=pair_label(catalog, source, target))
    chat_id, message_id = ref_of(callback)

    if message_id is not None:
        await safe_edit(bot, chat_id, message_id, card, keyboards.result_kb(callback_data.tid))


@router.callback_query(ResultCB.filter(F.action == "retry"))
async def retry(callback: CallbackQuery, callback_data: ResultCB, bot: Bot):
    user_id = callback.from_user.id
    record = await get_translation(user_id, callback_data.tid)
    saved = await find_saved_input(callback_data.tid)

    if record is None or saved is None or not isinstance(callback.message, Message):
        await ack(callback, texts.TOAST_EXPIRED, alert=True)
        return

    await ack(callback)

    chat_id, message_id = ref_of(callback)

    # Remove the old error card; the new progress message replaces it.
    await safe_delete(bot, chat_id, message_id)

    await run_exclusive(
        bot,
        chat_id,
        user_id,
        lambda: translate_job(
            bot=bot,
            chat_id=chat_id,
            user_id=user_id,
            source=record["source_language"],
            target=record["target_language"],
            saved_input=saved,
        ),
    )


@router.callback_query(ResultCB.filter(F.action == "close"))
async def close_message(callback: CallbackQuery, bot: Bot):
    await ack(callback)

    chat_id, message_id = ref_of(callback)

    await safe_delete(bot, chat_id, message_id)
