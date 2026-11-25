import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand, ErrorEvent
import logging_config
from config import BOT_TOKEN
from handlers import start, voice, settings, history, admin, plan
from database import init_db
from api.client import close_api_client


async def global_error_handler(event: ErrorEvent):
    error = event.exception

    logging.exception(
        "Unhandled exception occurred",
        exc_info=error,
    )

    if event.update.message:
        await event.update.message.answer(
            "❌ An unexpected error occurred. Please try again later."
        )
    elif event.update.callback_query:
        await event.update.callback_query.answer(
            "Something went wrong. Please try again.",
            show_alert=True,
        )

    return True


async def main():
    await init_db()
    
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.errors.register(global_error_handler)

    await bot.set_my_commands([
        BotCommand(command="start", description="Start the bot"),
        BotCommand(command="help", description="Help and instructions"),
        BotCommand(command="settings", description="Change languages"),
        BotCommand(command="history", description="Translation history"),
        BotCommand(command="plan", description="Subscription status"),
    ])

    dp.include_router(start.router)
    dp.include_router(voice.router)
    dp.include_router(settings.router)
    dp.include_router(history.router)
    dp.include_router(admin.router)
    dp.include_router(plan.router)

    print("Bot is running...")

    try:
        await dp.start_polling(bot)
    finally:
        try:
            await bot.session.close()
        finally:
            await close_api_client()

if __name__ == "__main__":
    asyncio.run(main())