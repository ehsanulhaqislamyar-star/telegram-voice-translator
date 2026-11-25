from aiogram import Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message

router = Router()


@router.message(CommandStart())
async def start_handler(message: Message):
    await message.answer(
        "👋 Welcome to Voice2Voice Translator!\n\n"
        "Send me a voice message, and I will translate it for you."
    )


@router.message(Command("help"))
async def help_handler(message: Message):
    await message.answer(
        "📚 Voice2Voice Translator Help\n\n"
        "🎙 Send a voice message:\n"
        "I will transcribe, translate, and generate audio.\n\n"
        "Available commands:\n"
        "/start - Start the bot\n"
        "/help - Show this help message\n"
        "/settings - Change translation languages\n"
        "/history - View translation history\n"
        "/plan - Check your subscription plan\n"
    )
