
import asyncio
import logging
import uuid
from pathlib import Path

import httpx
from aiogram import Router
from aiogram.types import Message, FSInputFile
from aiogram.exceptions import (
    TelegramNetworkError,
    TelegramAPIError,
)

from database import (
    get_user_settings,
    start_translation,
    finish_translation,
    fail_translation,
)
from services.translator import process_voice


router = Router()
logger = logging.getLogger(__name__)

DOWNLOAD_DIR = Path("downloads")
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Maximum voice file size: 12 MB
MAX_FILE_SIZE = 12 * 1024 * 1024

# Maximum voice duration: 59 seconds
MAX_VOICE_DURATION = 59

# Maximum concurrent translation requests
PROCESSING_SEMAPHORE = asyncio.Semaphore(2)


async def update_status(message: Message, text: str):
    try:
        await message.edit_text(text)
    except TelegramAPIError:
        logger.warning(
            "Could not update message status for chat %s",
            message.chat.id,
            exc_info=True,
        )

def get_error_message(error: Exception) -> str:
    if isinstance(error, TelegramNetworkError):
        return "📡 Telegram connection failed. Please try again."

    if isinstance(error, TelegramAPIError):
        return "⚠️ Telegram could not process your request."

    if isinstance(error, httpx.TimeoutException):
        return "⏱ The translation service took too long. Please try again."

    if isinstance(error, httpx.ConnectError):
        return "🌐 Could not connect to the translation service."

    if isinstance(error, httpx.HTTPStatusError):
        status_code = error.response.status_code

        if status_code == 400:
            return "❌ Invalid audio or unsupported language."

        if status_code == 413:
            return "❌ Audio file is too large."

        if status_code == 429:
            return "⚠️ Too many requests. Please try again later."

        if status_code >= 500:
            return "🔧 Translation server is temporarily unavailable."

    return "❌ Translation failed. Please try again later."

@router.message(lambda message: message.voice is not None)
async def voice_handler(message: Message, bot):

    voice = message.voice
    user_id = message.from_user.id

    # Validate file size before downloading
    if voice.file_size and voice.file_size > MAX_FILE_SIZE:
        await message.answer(
            "❌ Voice file is too large. Maximum size is 12 MB."
        )
        return

    # Validate voice duration
    if voice.duration > MAX_VOICE_DURATION:
        await message.answer(
            "❌ Voice message is too long. Maximum duration is 59 seconds."
        )
        return

    # Get user settings and register the request
    try:
        settings = await get_user_settings(user_id)

        source_language = settings["source_language"]
        target_language = settings["target_language"]

        translation_id, retry_after = await start_translation(
            user_id=user_id,
            source_language=source_language,
            target_language=target_language,
        )

    except Exception:
        logger.exception(
            "Could not register translation request for user %s",
            user_id,
        )

        await message.answer(
            "❌ Service temporarily unavailable. Please try again."
        )
        return

    # Check rate limit
    if translation_id is None:
        await message.answer(
            f"⏳ Request limit reached. Try again in {retry_after} seconds."
        )
        return

    input_path = DOWNLOAD_DIR / f"{uuid.uuid4().hex}.ogg"
    output_path = None
    status = None

    try:
        status = await message.answer(
            "⏳ Your request is queued..."
        )

        async with PROCESSING_SEMAPHORE:

            await update_status(
                status,
                "⏳ Processing your voice message..."
            )

            # Download voice from Telegram
            telegram_file = await bot.get_file(voice.file_id)

            await bot.download_file(
                telegram_file.file_path,
                destination=input_path,
            )

            # Verify downloaded file
            if not input_path.exists() or input_path.stat().st_size == 0:
                raise ValueError("Downloaded audio file is empty")

            if input_path.stat().st_size > MAX_FILE_SIZE:
                raise ValueError("Downloaded audio exceeds size limit")

            # Process translation
            result = await process_voice(
                file_path=str(input_path),
                source_language=source_language,
                target_language=target_language,
            )

            output_path = Path(result["audio_path"])

            if not output_path.is_file():
                raise FileNotFoundError(
                    "Translated audio file not found"
                )

            # Send translation text
            await message.answer(
                f"📝 Original text:\n{result['recognized_text']}\n\n"
                f"🌐 Translation:\n{result['translated_text']}"
            )

            # Send translated audio
            await message.answer_audio(
                audio=FSInputFile(output_path),
                caption="🔊 Translated Audio",
            )

            # Save successful translation in database
            await finish_translation(
                translation_id=translation_id,
                user_id=user_id,
                recognized_text=result["recognized_text"],
                translated_text=result["translated_text"],
            )

            await update_status(
                status,
                "✅ Translation completed successfully!"
            )

    except Exception as error:
        logger.exception(
            "Voice processing failed for user %s",
            user_id,
        )

        # Save failed translation in database
        try:
            await fail_translation(
                translation_id=translation_id,
                user_id=user_id,
                error_message=get_error_message(error),
            )
        except Exception:
            logger.exception(
                "Could not update translation history for user %s",
                user_id,
            )

        if status:
            await update_status(
                status,
                get_error_message(error),
            )
        else:
            await message.answer(
                get_error_message(error)
            )

    # finally:
    #     # Always clean up temporary files
    #     for path in (input_path, output_path):
    #         if path:
    #             try:
    #                 path.unlink(missing_ok=True)
    #             except OSError:
    #                 logger.exception(
    #                     "Could not remove temporary file: %s",
    #                     path,
    #                 )
