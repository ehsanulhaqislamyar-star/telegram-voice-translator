from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from config import ADMIN_IDS
from database import set_user_subscription

router = Router()


@router.message(Command("premium"))
async def activate_premium(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return

    args = message.text.split()

    if len(args) != 3:
        await message.answer(
            "Usage: /premium USER_ID DAYS"
        )
        return

    try:
        user_id = int(args[1])
        days = int(args[2])

        if user_id <= 0 or days <= 0:
            raise ValueError

    except ValueError:
        await message.answer("❌ Invalid user ID or days.")
        return

    await set_user_subscription(
        user_id=user_id,
        plan="premium",
        days=days,
    )

    await message.answer(
        f"✅ Premium activated for user {user_id} "
        f"for {days} days."
    )


@router.message(Command("free"))
async def deactivate_premium(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return

    args = message.text.split()

    if len(args) != 2:
        await message.answer("Usage: /free USER_ID")
        return

    try:
        user_id = int(args[1])
        if user_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Invalid user ID.")
        return

    await set_user_subscription(
        user_id=user_id,
        plan="free",
    )

    await message.answer(
        f"✅ User {user_id} is now on Free plan."
    )