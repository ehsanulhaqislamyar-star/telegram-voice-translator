import asyncio
import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from services.languages import flag_for, known_name

logger = logging.getLogger(__name__)

SEND_ATTEMPTS = 3
MAX_TRACKED_PANELS = 10_000

# The one "panel" (menu-like message) currently open per user, so a new one replaces the old one.
_LAST_PANEL: OrderedDict[int, int] = OrderedDict()


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------
def lang_name(catalog: list[dict], code: str) -> str:
    for item in catalog:
        if item["code"] == code:
            return item["name"]

    return known_name(code) or code.upper()


def lang_label(catalog: list[dict], code: str) -> str:
    name = lang_name(catalog, code)

    return f"{flag_for(code, name)} {name}"


def pair_label(catalog: list[dict], source: str, target: str) -> str:
    return f"{lang_label(catalog, source)} ➔ {lang_label(catalog, target)}"


def usage_bar(remaining: int, total: int, width: int = 10) -> tuple[str, int]:
    """Return (▰▰▰▱▱ bar, percent remaining)."""
    total = max(total, 1)
    remaining = max(0, min(remaining, total))

    filled = round(width * remaining / total)

    if remaining > 0 and filled == 0:
        filled = 1

    return "▰" * filled + "▱" * (width - filled), round(100 * remaining / total)


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)

    if hours:
        return f"{hours}h {minutes:02d}m"

    if minutes:
        return f"{minutes}m {secs:02d}s"

    return f"{secs}s"


# ---------------------------------------------------------------------------
# Telegram helpers: every call tolerates "message is gone / not modified / flood control"
# ---------------------------------------------------------------------------
async def with_retry[T](factory: Callable[[], Awaitable[T]], attempts: int = SEND_ATTEMPTS) -> T:
    """Run a Telegram call and respect flood control (RetryAfter) before giving up."""
    for attempt in range(1, attempts + 1):
        try:
            return await factory()
        except TelegramRetryAfter as error:
            if attempt == attempts:
                raise

            logger.warning("Telegram flood control: retrying in %s s", error.retry_after)
            await asyncio.sleep(error.retry_after + 0.5)

    raise RuntimeError("unreachable")  # pragma: no cover


async def ack(callback: CallbackQuery, text: str | None = None, *, alert: bool = False) -> None:
    """Answer a button press so Telegram's loading spinner disappears."""
    try:
        await callback.answer(text, show_alert=alert)
    except TelegramAPIError:
        logger.debug("Could not answer callback query", exc_info=True)


async def safe_edit(
    bot: Bot,
    chat_id: int,
    message_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> bool:
    """Edit a message in place. Returns False if it can't be edited (deleted, too old, ...)."""
    for attempt in (1, 2):
        try:
            await bot.edit_message_text(
                text=text,
                chat_id=chat_id,
                message_id=message_id,
                reply_markup=reply_markup,
            )
            return True
        except TelegramRetryAfter as error:
            if attempt == 2:
                return False

            await asyncio.sleep(error.retry_after + 0.5)
        except TelegramBadRequest as error:
            if "message is not modified" in str(error).lower():
                return True

            logger.info("Could not edit message %s: %s", message_id, error)
            return False
        except TelegramAPIError:
            logger.warning("Could not edit message %s", message_id, exc_info=True)
            return False

    return False


async def safe_delete(bot: Bot, chat_id: int, message_id: int | None) -> None:
    if message_id is None:
        return

    try:
        await bot.delete_message(chat_id, message_id)
    except TelegramAPIError:
        logger.debug("Could not delete message %s", message_id, exc_info=True)


async def delete_user_message(message: Message) -> None:
    """Remove the user's command/query message to keep the chat clean."""
    try:
        await message.delete()
    except TelegramAPIError:
        logger.debug("Could not delete user message", exc_info=True)


def ref_of(callback: CallbackQuery) -> tuple[int, int | None]:
    """(chat_id, message_id) of the message a button belongs to."""
    message = callback.message

    if isinstance(message, Message):
        return message.chat.id, message.message_id

    return callback.from_user.id, None


async def send_panel(
    bot: Bot,
    chat_id: int,
    user_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    """Send a new menu-like message and delete the user's previous one."""
    await safe_delete(bot, chat_id, _LAST_PANEL.pop(user_id, None))

    sent = await with_retry(lambda: bot.send_message(chat_id, text, reply_markup=reply_markup))

    _LAST_PANEL[user_id] = sent.message_id

    while len(_LAST_PANEL) > MAX_TRACKED_PANELS:
        _LAST_PANEL.popitem(last=False)

    return sent


async def show(
    bot: Bot,
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> int | None:
    """Show a screen by editing the message the button is on (or sending a fresh panel)."""
    chat_id, message_id = ref_of(callback)

    if message_id is not None and await safe_edit(bot, chat_id, message_id, text, reply_markup):
        return message_id

    sent = await send_panel(bot, chat_id, callback.from_user.id, text, reply_markup)

    return sent.message_id
