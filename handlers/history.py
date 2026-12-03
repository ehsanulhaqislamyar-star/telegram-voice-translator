from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from config import ENABLE_DELETE_HISTORY
from database import delete_user_texts, get_translation
from handlers.voice import send_voice_note
from services.audio import find_saved_output
from services.languages import get_catalog
from ui import keyboards, screens, texts
from ui.callbacks import HistoryCB
from ui.helpers import ack, delete_user_message, pair_label, ref_of, show

router = Router()


@router.callback_query(HistoryCB.filter(F.action == "list"))
async def history_page(callback: CallbackQuery, callback_data: HistoryCB, bot: Bot):
    await ack(callback)

    await show(bot, callback, *await screens.history_list(callback.from_user.id, callback_data.page))


@router.callback_query(HistoryCB.filter(F.action == "view"))
async def history_item(callback: CallbackQuery, callback_data: HistoryCB, bot: Bot):
    screen = await screens.history_detail(callback.from_user.id, callback_data.tid, callback_data.page)

    if screen is None:
        await ack(callback, texts.TOAST_GONE, alert=True)
        return

    await ack(callback)
    await show(bot, callback, *screen)


@router.callback_query(HistoryCB.filter(F.action == "replay"))
async def replay_voice(callback: CallbackQuery, callback_data: HistoryCB, bot: Bot):
    record = await get_translation(callback.from_user.id, callback_data.tid)
    path = await find_saved_output(callback_data.tid)

    if record is None or path is None:
        await ack(callback, texts.TOAST_VOICE_GONE, alert=True)
        return

    await ack(callback)

    chat_id, _message_id = ref_of(callback)
    catalog = await get_catalog()
    caption = f"🔊 <b>{pair_label(catalog, record['source_language'], record['target_language'])}</b>"

    await send_voice_note(bot, chat_id, path, caption=caption, reply_markup=keyboards.replay_kb())


if ENABLE_DELETE_HISTORY:

    @router.message(Command("deletehistory"))
    async def delete_history_handler(message: Message):
        if message.from_user is None:
            return

        await delete_user_texts(message.from_user.id)
        await delete_user_message(message)
        await message.answer(texts.HISTORY_DELETED, reply_markup=keyboards.back_to_menu())
