from aiogram import Bot, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from ui import screens
from ui.callbacks import MenuCB
from ui.helpers import ack, delete_user_message, send_panel, show

router = Router()


async def open_panel(message: Message, bot: Bot, state: FSMContext, screen: screens.Screen) -> None:
    """Commands open one fresh panel: the user's command and the previous panel are removed."""
    await state.clear()
    await delete_user_message(message)
    await send_panel(bot, message.chat.id, message.from_user.id, *screen)


@router.message(CommandStart())
@router.message(Command("menu"))
async def start_handler(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None:
        return

    await open_panel(message, bot, state, await screens.dashboard(message.from_user.id))


@router.message(Command("help"))
async def help_command(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None:
        return

    await open_panel(message, bot, state, screens.help_screen())


@router.message(Command("plan"))
async def plan_command(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None:
        return

    await open_panel(message, bot, state, await screens.plan(message.from_user.id))


@router.message(Command("languages", "settings"))
async def languages_command(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None:
        return

    await open_panel(message, bot, state, await screens.languages_menu(message.from_user.id))


@router.message(Command("history"))
async def history_command(message: Message, bot: Bot, state: FSMContext):
    if message.from_user is None:
        return

    await open_panel(message, bot, state, await screens.history_list(message.from_user.id))


@router.callback_query(MenuCB.filter())
async def menu_callback(callback: CallbackQuery, callback_data: MenuCB, bot: Bot, state: FSMContext):
    await ack(callback)

    action = callback_data.action

    if action == "noop":
        return

    await state.clear()

    user_id = callback.from_user.id

    if action == "translate":
        screen = await screens.translate_prompt(user_id)
    elif action == "languages":
        screen = await screens.languages_menu(user_id)
    elif action == "history":
        screen = await screens.history_list(user_id)
    elif action == "plan":
        screen = await screens.plan(user_id)
    elif action == "help":
        screen = screens.help_screen()
    else:
        screen = await screens.dashboard(user_id)

    await show(bot, callback, *screen)
