from aiogram.fsm.state import State, StatesGroup


class LanguageSearch(StatesGroup):
    """The user tapped 🔍 and the next text message is a language search query.

    FSM data: role, tid, origin, chat_id, panel_id (the selector message to edit).
    """

    waiting_query = State()
