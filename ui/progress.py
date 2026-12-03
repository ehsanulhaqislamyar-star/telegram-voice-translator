import asyncio

from aiogram import Bot
from aiogram.types import Message

from ui import texts
from ui.helpers import safe_edit


class Progress:
    """One status message that is edited through the processing steps (never re-sent)."""

    def __init__(self, bot: Bot, status: Message, pair: str, step: int = 0):
        self.bot = bot
        self.chat_id = status.chat.id
        self.message_id = status.message_id
        self.pair = pair
        self.step = step
        self._task: asyncio.Task | None = None

    async def set(self, step: int) -> None:
        if step <= self.step:
            return

        self.step = step

        await safe_edit(self.bot, self.chat_id, self.message_id, texts.progress(step, self.pair))

    def advance_after(self, step: int, delay: float) -> None:
        """Move to `step` after `delay` seconds unless something else moves it first."""
        self.cancel()
        self._task = asyncio.create_task(self._later(step, delay))

    async def _later(self, step: int, delay: float) -> None:
        await asyncio.sleep(delay)
        await self.set(step)

    def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()

        self._task = None
