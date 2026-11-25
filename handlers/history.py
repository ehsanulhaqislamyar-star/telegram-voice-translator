
from datetime import datetime
from html import escape

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from database import get_translation_history


router = Router()


@router.message(Command("history"))
async def history_handler(message: Message):

    records = await get_translation_history(
        user_id=message.from_user.id,
        limit=5,
    )

    if not records:
        await message.answer(
            "📭 You don't have any translation history yet."
        )
        return

    lines = ["📚 <b>Your Recent Translations</b>\n"]

    for record in records:

        created_at = datetime.fromtimestamp(
            record["created_at"]
        ).strftime("%Y-%m-%d %H:%M")

        status = record["status"].upper()

        lines.append(
            f"🆔 <b>Translation #{record['id']}</b>\n"
            f"📅 {created_at}\n"
            f"🔄 {escape(record['source_language'])} → "
            f"{escape(record['target_language'])}\n"
            f"📌 Status: {escape(status)}"
        )

        if record["recognized_text"]:
            original = escape(
                record["recognized_text"][:250]
            )
            lines.append(f"📝 Original: {original}")

        if record["translated_text"]:
            translated = escape(
                record["translated_text"][:250]
            )
            lines.append(f"🌐 Translation: {translated}")

        if record["error_message"]:
            error = escape(record["error_message"][:150])
            lines.append(f"⚠️ Error: {error}")

        lines.append("")

    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
    )
