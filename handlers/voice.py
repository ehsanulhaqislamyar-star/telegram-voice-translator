import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile, InlineKeyboardMarkup, Message

from config import (
    DOWNLOAD_DIR,
    MAX_CONCURRENT_JOBS,
    MAX_FILE_SIZE,
    MAX_VOICE_DURATION,
    PROGRESS_STAGE_DELAY,
)
from database import (
    fail_translation,
    finish_translation,
    get_translation,
    get_user_settings,
    start_translation,
)
from services.audio import (
    MediaError,
    extension_for,
    prepare_voice_note,
    remove_file,
    verify_download,
    verify_output,
)
from services.languages import get_catalog
from services.translator import process_voice
from ui import keyboards, texts
from ui.helpers import pair_label, safe_delete, safe_edit, with_retry
from ui.progress import Progress

router = Router()
logger = logging.getLogger(__name__)

PROCESSING_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_JOBS)

# Users whose request is currently being processed (one at a time per user).
IN_FLIGHT: set[int] = set()

# Failures where simply running the saved recording again can help.
RETRYABLE = {"timeout", "unavailable", "overloaded", "telegram", "generic"}


@dataclass(frozen=True)
class Upload:
    file_id: str
    ext: str


def classify(error: Exception) -> str:
    """Map an exception to the key of a friendly error card."""
    if isinstance(error, MediaError):
        return error.kind

    if isinstance(error, TelegramAPIError):
        return "telegram"

    if isinstance(error, httpx.TimeoutException):
        return "timeout"

    if isinstance(error, httpx.ConnectError):
        return "unavailable"

    if isinstance(error, httpx.HTTPStatusError):
        status_code = error.response.status_code

        if status_code in (400, 415, 422):
            return "bad_audio"

        if status_code == 413:
            return "too_large"

        if status_code == 429:
            return "overloaded"

        if status_code >= 500:
            return "unavailable"

    return "generic"


def extract_upload(message: Message) -> Upload:
    """Validate the incoming media; raise MediaError with a friendly kind if it can't be used."""
    size = duration = None
    extension: str | None

    if message.voice:
        extension = "ogg"
        size, duration = message.voice.file_size, message.voice.duration
        file_id = message.voice.file_id
    elif message.audio:
        extension = extension_for(message.audio.file_name, message.audio.mime_type)
        size, duration = message.audio.file_size, message.audio.duration
        file_id = message.audio.file_id
    elif message.document:
        extension = extension_for(message.document.file_name, message.document.mime_type)
        size = message.document.file_size
        file_id = message.document.file_id
    else:
        raise MediaError("unsupported")

    if extension is None:
        raise MediaError("unsupported")

    if size and size > MAX_FILE_SIZE:
        raise MediaError("too_large")

    if duration and duration > MAX_VOICE_DURATION:
        raise MediaError("too_long")

    return Upload(file_id=file_id, ext=extension)


async def _send(
    bot: Bot,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    return await with_retry(lambda: bot.send_message(chat_id, text, reply_markup=reply_markup))


async def _send_error(bot: Bot, chat_id: int, kind: str, retry_tid: int | None = None) -> None:
    try:
        await _send(bot, chat_id, texts.error_card(kind), keyboards.error_kb(retry_tid))
    except TelegramAPIError:
        logger.warning("Could not send the error card", exc_info=True)


async def _show_error(
    bot: Bot, chat_id: int, status: Message | None, kind: str, retry_tid: int | None
) -> None:
    """Turn the progress message into an error card (or send one if it can't be edited)."""
    text = texts.error_card(kind)
    keyboard = keyboards.delivery_failed_kb() if kind == "delivery" else keyboards.error_kb(retry_tid)

    if status is not None and await safe_edit(bot, chat_id, status.message_id, text, keyboard):
        return

    try:
        await _send(bot, chat_id, text, keyboard)
    except TelegramAPIError:
        logger.warning("Could not send the error card", exc_info=True)


async def send_voice_note(
    bot: Bot,
    chat_id: int,
    path: Path,
    caption: str | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Send audio so it plays in Telegram's native voice player (OGG/OPUS when ffmpeg is available)."""
    send_path, temporary = await prepare_voice_note(path)

    try:
        try:
            await with_retry(
                lambda: bot.send_voice(
                    chat_id,
                    voice=FSInputFile(send_path),
                    caption=caption,
                    reply_markup=reply_markup,
                )
            )
        except TelegramBadRequest as error:
            # Users who block voice messages from non-contacts can still get a normal audio file.
            if "VOICE_MESSAGES_FORBIDDEN" not in str(error):
                raise

            await with_retry(
                lambda: bot.send_audio(
                    chat_id,
                    audio=FSInputFile(path),
                    caption=caption,
                    reply_markup=reply_markup,
                )
            )
    finally:
        if temporary:
            remove_file(send_path)


async def _download(bot: Bot, upload: Upload, translation_id: int) -> Path:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # Files are named <id>_in_* so the recording can be found again for retries and re-translation.
    path = DOWNLOAD_DIR / f"{translation_id}_in_{uuid.uuid4().hex[:8]}.{upload.ext}"

    telegram_file = await bot.get_file(upload.file_id)
    await bot.download_file(telegram_file.file_path, destination=path)

    await asyncio.to_thread(verify_download, path)

    return path


async def _on_stage(progress: Progress, name: str) -> None:
    if name == "generating":
        progress.cancel()
        await progress.set(4)


async def _deliver(bot: Bot, chat_id: int, user_id: int, translation_id: int, output_path: Path) -> None:
    record = await get_translation(user_id, translation_id)
    catalog = await get_catalog()
    settings = await get_user_settings(user_id)

    next_pair = pair_label(catalog, settings["source_language"], settings["target_language"])

    await send_voice_note(bot, chat_id, output_path)
    await _send(
        bot,
        chat_id,
        texts.result_card(record, catalog, next_pair=next_pair),
        keyboards.result_kb(translation_id),
    )


async def translate_job(
    *,
    bot: Bot,
    chat_id: int,
    user_id: int,
    source: str,
    target: str,
    upload: Upload | None = None,
    saved_input: Path | None = None,
) -> None:
    """Run the whole pipeline for one request with a single live progress message.

    Either `upload` (a fresh Telegram file) or `saved_input` (a recording that is already on disk,
    used for retries and "translate to another language") is given.
    """
    catalog = await get_catalog()
    pair = pair_label(catalog, source, target)

    try:
        translation_id, retry_after = await start_translation(
            user_id=user_id,
            source_language=source,
            target_language=target,
        )
    except Exception:
        logger.exception("Could not register translation request for user %s", user_id)
        await _send_error(bot, chat_id, "unavailable")
        return

    if translation_id is None:
        await _send(bot, chat_id, texts.limit_card(retry_after), keyboards.limit_kb())
        return

    status: Message | None = None
    progress: Progress | None = None
    input_path = saved_input

    try:
        queued = PROCESSING_SEMAPHORE.locked()

        status = await _send(bot, chat_id, texts.queue(pair) if queued else texts.progress(1, pair))
        progress = Progress(bot, status, pair, step=0 if queued else 1)

        async with PROCESSING_SEMAPHORE:
            await progress.set(1)

            if input_path is None:
                input_path = await _download(bot, upload, translation_id)

            await progress.set(2)
            progress.advance_after(3, PROGRESS_STAGE_DELAY)

            result = await process_voice(
                file_path=str(input_path),
                source_language=source,
                target_language=target,
                translation_id=translation_id,
                on_stage=lambda name: _on_stage(progress, name),
            )

            progress.cancel()

            output_path = Path(result["audio_path"])
            verify_output(output_path)

            # Persist FIRST: the backend work is done at this point, so the row must be
            # 'completed' no matter what happens while delivering.
            updated = await finish_translation(
                translation_id=translation_id,
                user_id=user_id,
                recognized_text=result["recognized_text"],
                translated_text=result["translated_text"],
            )

            if not updated:
                logger.warning("Translation %s was not in 'processing' state", translation_id)

        # Delivery happens outside the semaphore so a slow upload does not hold a processing slot.
        try:
            await _deliver(bot, chat_id, user_id, translation_id, output_path)
        except TelegramAPIError:
            logger.exception("Delivery to Telegram failed for user %s", user_id)
            await _show_error(bot, chat_id, status, "delivery", None)
            return

        await safe_delete(bot, chat_id, status.message_id)

    except Exception as error:
        if progress is not None:
            progress.cancel()

        kind = classify(error)
        logger.exception("Translation %s failed for user %s (%s)", translation_id, user_id, kind)

        try:
            await fail_translation(
                translation_id=translation_id,
                user_id=user_id,
                error_message=texts.error_summary(kind),
            )
        except Exception:
            logger.exception("Could not mark translation %s as failed", translation_id)

        # "Try Again" re-runs the saved recording; it only makes sense if the file exists.
        retry_tid = translation_id if input_path is not None and kind in RETRYABLE else None

        await _show_error(bot, chat_id, status, kind, retry_tid)


async def run_exclusive(
    bot: Bot,
    chat_id: int,
    user_id: int,
    job: Callable[[], Awaitable[None]],
) -> bool:
    """Run a job unless this user already has one running (one request at a time per user)."""
    if user_id in IN_FLIGHT:
        await _send_error(bot, chat_id, "busy")
        return False

    # Check-and-add has no await in between, so it is atomic in asyncio.
    IN_FLIGHT.add(user_id)

    try:
        await job()
    finally:
        IN_FLIGHT.discard(user_id)

    return True


@router.message(F.chat.type == "private", F.voice | F.audio | F.document | F.video_note | F.video)
async def media_handler(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None:
        return

    await state.clear()

    chat_id = message.chat.id
    user_id = message.from_user.id

    try:
        upload = extract_upload(message)
    except MediaError as error:
        await _send_error(bot, chat_id, error.kind)
        return

    async def job() -> None:
        try:
            settings = await get_user_settings(user_id)
        except Exception:
            logger.exception("Could not load settings for user %s", user_id)
            await _send_error(bot, chat_id, "unavailable")
            return

        await translate_job(
            bot=bot,
            chat_id=chat_id,
            user_id=user_id,
            source=settings["source_language"],
            target=settings["target_language"],
            upload=upload,
        )

    await run_exclusive(bot, chat_id, user_id, job)
