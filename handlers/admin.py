import asyncio
import logging
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from config import ADMIN_IDS, DOWNLOAD_DIR
from database import get_admin_stats, set_user_subscription
from services.health import check_api_health
from services.languages import get_catalog
from services.maintenance import directory_size
from ui import keyboards, texts
from ui.callbacks import AdminCB
from ui.helpers import ack, delete_user_message, ref_of, safe_delete, send_panel, show

router = Router()
logger = logging.getLogger(__name__)

MAX_PREMIUM_DAYS = 3650


def _is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in ADMIN_IDS


async def _stats_screen() -> tuple[str, InlineKeyboardMarkup]:
    stats = await get_admin_stats()
    health = await check_api_health()
    catalog = await get_catalog()

    size = await asyncio.to_thread(directory_size, DOWNLOAD_DIR)

    return texts.stats(stats, health, size / (1024 * 1024), catalog, datetime.now(UTC)), keyboards.stats_kb()


@router.message(Command("stats"))
async def stats_command(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return

    await state.clear()
    await delete_user_message(message)

    text, keyboard = await _stats_screen()

    await send_panel(bot, message.chat.id, message.from_user.id, text, keyboard)


@router.callback_query(AdminCB.filter(F.action == "stats"))
async def stats_refresh(callback: CallbackQuery, bot: Bot):
    if not _is_admin(callback.from_user.id):
        await ack(callback)
        return

    await ack(callback)

    await show(bot, callback, *await _stats_screen())


@router.callback_query(AdminCB.filter(F.action == "close"))
async def stats_close(callback: CallbackQuery, bot: Bot):
    await ack(callback)

    chat_id, message_id = ref_of(callback)

    await safe_delete(bot, chat_id, message_id)


@router.message(Command("premium"))
async def activate_premium(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return

    parts = (message.text or "").split()

    if len(parts) < 2:
        await message.answer("Usage: /premium USER_ID [DAYS]")
        return

    try:
        user_id = int(parts[1])
        days = int(parts[2]) if len(parts) >= 3 else 30

        if user_id <= 0 or not 0 < days <= MAX_PREMIUM_DAYS:
            raise ValueError

    except ValueError:
        await message.answer(
            "That doesn't look right. USER_ID must be a positive number "
            f"and DAYS must be between 1 and {MAX_PREMIUM_DAYS}."
        )
        return

    await set_user_subscription(user_id=user_id, plan="premium", days=days)

    logger.info("ADMIN %s set premium for user %s (%s days)", message.from_user.id, user_id, days)

    await message.answer(f"✅ Premium activated for user {user_id} for {days} days.")


@router.message(Command("free"))
async def set_free_plan(message: Message):
    if message.from_user is None or not _is_admin(message.from_user.id):
        return

    parts = (message.text or "").split()

    if len(parts) != 2:
        await message.answer("Usage: /free USER_ID")
        return

    try:
        user_id = int(parts[1])

        if user_id <= 0:
            raise ValueError

    except ValueError:
        await message.answer("USER_ID must be a positive number.")
        return

    await set_user_subscription(user_id=user_id, plan="free")

    logger.info("ADMIN %s set free plan for user %s", message.from_user.id, user_id)

    await message.answer(f"✅ User {user_id} moved to the free plan.")
