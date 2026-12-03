from aiogram import Router
from aiogram.filters import StateFilter
from aiogram.types import CallbackQuery, Message

from ui import keyboards, texts
from ui.helpers import ack

router = Router()


@router.message(StateFilter(None))
async def fallback_message(message: Message):
    """Anything nobody else handled: plain text, stickers, photos... (unknown commands are ignored)."""
    if message.chat.type != "private":
        return

    if message.text and message.text.startswith("/"):
        return

    await message.answer(texts.FALLBACK, reply_markup=keyboards.fallback_kb())


@router.callback_query()
async def fallback_callback(callback: CallbackQuery):
    """Buttons from old messages (or an older version of the bot): stop the spinner politely."""
    await ack(callback, texts.TOAST_EXPIRED_BUTTON)
