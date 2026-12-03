import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BotCommand, ErrorEvent

from api.client import close_api_client
from config import BOT_TOKEN, DOWNLOAD_DIR, ENABLE_DELETE_HISTORY
from database import init_db
from handlers import admin, fallback, history, languages, menu, results, voice
from logging_config import setup_logging
from services.maintenance import log_download_usage, maintenance_enabled, maintenance_loop
from ui import keyboards, texts
from ui.helpers import ack

logger = logging.getLogger(__name__)


async def global_error_handler(event: ErrorEvent) -> bool:
    logger.error("Unhandled exception", exc_info=event.exception)

    update = event.update

    try:
        if update.message:
            await update.message.answer(texts.UNEXPECTED_ERROR, reply_markup=keyboards.back_to_menu())

        elif update.callback_query:
            await ack(update.callback_query, "Something went wrong. Please try again.", alert=True)

    except TelegramAPIError:
        # e.g. the user blocked the bot; the original error is already logged.
        logger.warning("Could not notify the user about an error", exc_info=True)

    return True


def build_commands() -> list[BotCommand]:
    commands = [
        BotCommand(command="start", description="Open the main menu"),
        BotCommand(command="languages", description="Choose your languages"),
        BotCommand(command="history", description="Recent translations"),
        BotCommand(command="plan", description="Your plan and usage"),
        BotCommand(command="help", description="How to use the bot"),
    ]

    if ENABLE_DELETE_HISTORY:
        commands.append(BotCommand(command="deletehistory", description="Delete saved texts"))

    return commands


async def main() -> None:
    setup_logging()

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    await init_db()
    await asyncio.to_thread(log_download_usage)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    maintenance_task: asyncio.Task | None = None

    try:
        dp = Dispatcher()
        dp.errors.register(global_error_handler)

        await bot.set_my_commands(build_commands())

        dp.include_router(menu.router)  # commands and main-menu buttons
        dp.include_router(languages.router)  # selector, search (FSM), swap
        dp.include_router(history.router)
        dp.include_router(results.router)  # result-card buttons
        dp.include_router(voice.router)  # voice notes and audio files
        dp.include_router(admin.router)
        dp.include_router(fallback.router)  # must stay last: catch-all

        if maintenance_enabled():
            maintenance_task = asyncio.create_task(maintenance_loop())

        logger.info("Bot is running...")

        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

    finally:
        if maintenance_task is not None:
            maintenance_task.cancel()

            with contextlib.suppress(asyncio.CancelledError):
                await maintenance_task

        try:
            await bot.session.close()
        finally:
            await close_api_client()


if __name__ == "__main__":
    asyncio.run(main())
