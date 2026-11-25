
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from database import get_user_plan_status

router = Router()


@router.message(Command("plan"))
async def show_plan(message: Message):
    status = await get_user_plan_status(message.from_user.id)

    plan = status["plan"].upper()
    used = status["used_requests"]
    maximum = status["max_requests"]
    remaining = status["remaining_requests"]

    text = (
        "📊 Your Subscription Status\n\n"
        f"💎 Plan: {plan}\n"
        f"📈 Requests used: {used}/{maximum}\n"
        f"✅ Remaining requests: {remaining}\n"
        "⏱ Rate limit window: 10 minutes"
    )

    if status["expires_at"]:
        text += f"\n📅 Expires at: {status['expires_at']}"

    await message.answer(text)
