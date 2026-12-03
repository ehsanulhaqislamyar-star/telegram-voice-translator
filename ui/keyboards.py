from datetime import UTC, datetime
from math import ceil

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from services.languages import flag_for
from ui.callbacks import AdminCB, HistoryCB, LangCB, MenuCB, ResultCB

PAGE_SIZE = 10  # languages per page in the 2-column grid
HISTORY_PAGE_SIZE = 5
MAX_SEARCH_RESULTS = 8

BACK_TO_MENU = "⬅️ Back to Menu"


def btn(text: str, data: CallbackData) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data.pack())


def kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def home_button(text: str = BACK_TO_MENU) -> InlineKeyboardButton:
    return btn(text, MenuCB(action="home"))


# ---------------------------------------------------------------------------
# Main screens
# ---------------------------------------------------------------------------
def main_menu() -> InlineKeyboardMarkup:
    return kb(
        [
            btn("🎙️ Translate Audio", MenuCB(action="translate")),
            btn("🌐 Languages", MenuCB(action="languages")),
        ],
        [btn("📜 History", MenuCB(action="history")), btn("📊 My Plan", MenuCB(action="plan"))],
        [btn("❓ Help", MenuCB(action="help"))],
    )


def back_to_menu() -> InlineKeyboardMarkup:
    return kb([home_button()])


def translate_prompt_kb() -> InlineKeyboardMarkup:
    return kb(
        [
            btn("🌐 Change Languages", MenuCB(action="languages")),
            btn("⇄ Swap", LangCB(action="swap", origin="t")),
        ],
        [home_button()],
    )


def languages_menu_kb(source_label: str, target_label: str) -> InlineKeyboardMarkup:
    return kb(
        [btn(f"📥 From: {source_label}", LangCB(action="open", role="source", origin="m"))],
        [btn(f"📤 To: {target_label}", LangCB(action="open", role="target", origin="m"))],
        [btn("⇄ Swap Languages", LangCB(action="swap", origin="m"))],
        [home_button()],
    )


def help_kb() -> InlineKeyboardMarkup:
    return kb([btn("🎙️ Translate Audio", MenuCB(action="translate"))], [home_button()])


def plan_kb() -> InlineKeyboardMarkup:
    return kb([btn("🔄 Refresh", MenuCB(action="plan"))], [home_button()])


def fallback_kb() -> InlineKeyboardMarkup:
    return kb(
        [btn("🌐 Languages", MenuCB(action="languages")), btn("📜 History", MenuCB(action="history"))],
        [home_button("🏠 Main Menu")],
    )


# ---------------------------------------------------------------------------
# Language selector
# ---------------------------------------------------------------------------
def _language_text(item: dict, current: str | None) -> str:
    mark = "✓ " if item["code"] == current else ""

    return f"{mark}{flag_for(item['code'], item['name'])} {item['name']}"


def _selector_back(role: str, origin: str, tid: int) -> InlineKeyboardButton:
    if origin == "r":
        return btn("⬅️ Back", ResultCB(action="card", tid=tid))

    if origin == "h":
        return btn("⬅️ Back", HistoryCB(action="view", tid=tid))

    if origin == "t":
        return btn("⬅️ Back", MenuCB(action="translate"))

    return btn("⬅️ Back", MenuCB(action="languages"))


def selector_kb(
    catalog: list[dict],
    pinned: list[str],
    current: str | None,
    *,
    role: str,
    page: int,
    tid: int,
    origin: str,
    exclude: tuple[str, ...] = (),
) -> InlineKeyboardMarkup:
    by_code = {item["code"]: item for item in catalog}
    quick = [by_code[code] for code in pinned if code in by_code]

    rest = sorted(
        (item for item in catalog if item["code"] not in pinned and item["code"] not in exclude),
        key=lambda item: item["name"].lower(),
    )

    pages = max(1, ceil(len(rest) / PAGE_SIZE))
    page = min(max(page, 0), pages - 1)

    def pick(item: dict) -> InlineKeyboardButton:
        data = LangCB(action="pick", role=role, code=item["code"], tid=tid, origin=origin)
        return btn(_language_text(item, current), data)

    rows: list[list[InlineKeyboardButton]] = []

    if quick:
        rows.append([pick(item) for item in quick])

    chunk = rest[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]

    for index in range(0, len(chunk), 2):
        rows.append([pick(item) for item in chunk[index : index + 2]])

    if pages > 1:
        nav = []

        if page > 0:
            nav.append(btn("⬅️ Prev", LangCB(action="page", role=role, page=page - 1, tid=tid, origin=origin)))

        nav.append(btn(f"{page + 1}/{pages}", MenuCB(action="noop")))

        if page < pages - 1:
            nav.append(btn("Next ➡️", LangCB(action="page", role=role, page=page + 1, tid=tid, origin=origin)))

        rows.append(nav)

    rows.append([btn("🔍 Search Language", LangCB(action="search", role=role, tid=tid, origin=origin))])
    rows.append([_selector_back(role, origin, tid), home_button("🏠 Main Menu")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def search_prompt_kb(role: str, tid: int, origin: str) -> InlineKeyboardMarkup:
    return kb(
        [btn("✖ Cancel", LangCB(action="cancel", role=role, tid=tid, origin=origin))],
        [home_button("🏠 Main Menu")],
    )


def search_results_kb(matches: list[dict], *, role: str, tid: int, origin: str) -> InlineKeyboardMarkup:
    def pick(item: dict) -> InlineKeyboardButton:
        data = LangCB(action="pick", role=role, code=item["code"], tid=tid, origin=origin)
        return btn(_language_text(item, None), data)

    shown = matches[:MAX_SEARCH_RESULTS]
    rows = [[pick(item) for item in shown[index : index + 2]] for index in range(0, len(shown), 2)]

    rows.append([btn("✖ Cancel", LangCB(action="cancel", role=role, tid=tid, origin=origin))])
    rows.append([home_button("🏠 Main Menu")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------------------
# Results, errors, history
# ---------------------------------------------------------------------------
def result_kb(tid: int) -> InlineKeyboardMarkup:
    return kb(
        [
            btn(
                "🔁 Translate to Another Language",
                LangCB(action="open", role="retarget", tid=tid, origin="r"),
            )
        ],
        [btn("⇄ Swap Languages", ResultCB(action="swap", tid=tid)), home_button("🏠 Main Menu")],
    )


def replay_kb() -> InlineKeyboardMarkup:
    return kb([btn("✖ Close", ResultCB(action="close"))])


def error_kb(retry_tid: int | None = None) -> InlineKeyboardMarkup:
    retry = ResultCB(action="retry", tid=retry_tid) if retry_tid else MenuCB(action="translate")

    return kb([btn("🔄 Try Again", retry)], [home_button()])


def delivery_failed_kb() -> InlineKeyboardMarkup:
    return kb([btn("📜 Open History", MenuCB(action="history"))], [home_button()])


def limit_kb() -> InlineKeyboardMarkup:
    return kb([btn("📊 My Plan", MenuCB(action="plan"))], [home_button()])


def history_item_text(record: dict, catalog: list[dict]) -> str:
    mark = {"completed": "✅", "failed": "⚠️"}.get(record["status"], "⏳")
    flags = f"{flag_for(record['source_language'])}➔{flag_for(record['target_language'])}"
    day = datetime.fromtimestamp(record["created_at"], tz=UTC).strftime("%b %d")
    snippet = (record["recognized_text"] or record["error_message"] or "No text").replace("\n", " ")

    if len(snippet) > 22:
        snippet = snippet[:21] + "…"

    return f"{mark} {flags} · {day} · {snippet}"


def history_kb(records: list[dict], catalog: list[dict], page: int, pages: int) -> InlineKeyboardMarkup:
    rows = [
        [btn(history_item_text(record, catalog), HistoryCB(action="view", tid=record["id"], page=page))]
        for record in records
    ]

    if pages > 1:
        nav = []

        if page > 0:
            nav.append(btn("⬅️ Prev", HistoryCB(action="list", page=page - 1)))

        nav.append(btn(f"{page + 1}/{pages}", MenuCB(action="noop")))

        if page < pages - 1:
            nav.append(btn("Next ➡️", HistoryCB(action="list", page=page + 1)))

        rows.append(nav)

    rows.append([home_button()])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def history_empty_kb() -> InlineKeyboardMarkup:
    return kb([btn("🎙️ Translate Audio", MenuCB(action="translate"))], [home_button()])


def history_detail_kb(tid: int, page: int, *, can_replay: bool, can_retarget: bool) -> InlineKeyboardMarkup:
    actions = []

    if can_replay:
        actions.append(btn("🔊 Play Again", HistoryCB(action="replay", tid=tid, page=page)))

    if can_retarget:
        actions.append(
            btn("🔁 Another Language", LangCB(action="open", role="retarget", tid=tid, origin="h"))
        )

    rows = [actions] if actions else []
    rows.append([btn("⬅️ Back to History", HistoryCB(action="list", page=page)), home_button("🏠 Menu")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def stats_kb() -> InlineKeyboardMarkup:
    return kb([btn("🔄 Refresh", AdminCB(action="stats")), btn("✖ Close", AdminCB(action="close"))])
