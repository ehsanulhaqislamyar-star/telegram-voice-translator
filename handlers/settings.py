
import logging

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database import get_user_settings, update_user_language
from services.languages import get_supported_languages


router = Router()
logger = logging.getLogger(__name__)


class LanguageCallback(CallbackData, prefix="lang"):
    role: str
    code: str


async def show_settings(message: Message, user_id: int):
    try:
        languages = await get_supported_languages()
        settings = await get_user_settings(user_id)

        language_names = {
            item["code"]: item["name"]
            for item in languages
        }

        source = language_names.get(
            settings["source_language"],
            settings["source_language"],
        )
        target = language_names.get(
            settings["target_language"],
            settings["target_language"],
        )

        builder = InlineKeyboardBuilder()
        builder.button(
            text="Change Source Language",
            callback_data="select_source",
        )
        builder.button(
            text="Change Target Language",
            callback_data="select_target",
        )
        builder.adjust(1)

        await message.answer(
            f"⚙️ Translation Settings\n\n"
            f"📥 Source: {source}\n"
            f"📤 Target: {target}",
            reply_markup=builder.as_markup(),
        )

    except Exception:
        logger.exception("Failed to display language settings")
        await message.answer(
            "❌ Could not load settings. Please try again later."
        )


@router.message(Command("settings"))
async def settings_handler(message: Message):
    await show_settings(message, message.from_user.id)


@router.callback_query(
    F.data.in_({"select_source", "select_target"})
)
async def language_selection_handler(query: CallbackQuery):
    role = query.data.replace("select_", "")

    try:
        languages = await get_supported_languages()

        builder = InlineKeyboardBuilder()

        for item in languages:
            builder.button(
                text=item["name"],
                callback_data=LanguageCallback(
                    role=role,
                    code=item["code"],
                ).pack(),
            )

        builder.adjust(2)

        await query.message.edit_text(
            f"Select your {role} language:",
            reply_markup=builder.as_markup(),
        )

        await query.answer()

    except Exception:
        logger.exception("Failed to load language selection")
        await query.answer(
            "Could not load languages. Please try again.",
            show_alert=True,
        )


@router.callback_query(LanguageCallback.filter())
async def save_language_handler(
    query: CallbackQuery,
    callback_data: LanguageCallback,
):
    if callback_data.role not in {"source", "target"}:
        await query.answer("Invalid selection!", show_alert=True)
        return

    try:
        languages = await get_supported_languages()

        valid_codes = {
            item["code"] for item in languages
        }

        if callback_data.code not in valid_codes:
            await query.answer(
                "Unsupported language!",
                show_alert=True,
            )
            return

        await update_user_language(
            user_id=query.from_user.id,
            role=callback_data.role,
            language_code=callback_data.code,
        )

        await query.answer("Language saved!")

        await show_settings(
            query.message,
            query.from_user.id,
        )

    except Exception:
        logger.exception("Failed to save language")
        await query.answer(
            "Could not save language. Please try again.",
            show_alert=True,
        )
