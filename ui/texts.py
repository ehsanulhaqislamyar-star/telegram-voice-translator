"""All user-facing copy (English only) and the HTML renderers for every screen."""

from datetime import UTC, datetime
from html import escape

from config import MAX_FILE_SIZE, MAX_VOICE_DURATION, RATE_LIMIT_WINDOW
from ui.helpers import format_duration, pair_label, usage_bar

DIVIDER = "┄" * 16
MAX_MB = MAX_FILE_SIZE // (1024 * 1024)
FORMATS = "WAV · MP3 · OGG · M4A"
CLIP = 1500

# Short toasts / alerts shown on button presses
TOAST_EXPIRED = "The original recording is no longer available. Please send the audio again."
TOAST_SAME_LANGUAGE = "Pick a language that's different from the original one."
TOAST_UNSUPPORTED = "That language isn't supported."
TOAST_GONE = "That item is no longer available."
TOAST_VOICE_GONE = "The audio for this translation is no longer available."
TOAST_EXPIRED_BUTTON = "This button has expired. Open the menu to continue."


def _clip(text: str) -> str:
    return text if len(text) <= CLIP else text[: CLIP - 1] + "…"


def _quote(text: str) -> str:
    text = _clip(text)
    tag = "<blockquote expandable>" if len(text) > 500 else "<blockquote>"

    return f"{tag}{escape(text)}</blockquote>"


def _date(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=UTC).strftime("%b %d, %Y · %H:%M UTC")


# ---------------------------------------------------------------------------
# Main screens
# ---------------------------------------------------------------------------
def dashboard(pair: str) -> str:
    return (
        "<b>🎙️ Voice2Voice Translator</b>\n"
        f"{DIVIDER}\n"
        "Speak in one language, hear it in another.\n\n"
        "<b>Current languages</b>\n"
        f"{pair}\n\n"
        "Send a voice note or an audio file, or pick an option below."
    )


def translate_prompt(pair: str) -> str:
    return (
        "<b>🎙️ Translate Audio</b>\n"
        f"{DIVIDER}\n"
        "Send me a voice note or an audio file now.\n\n"
        "<b>Languages</b>\n"
        f"{pair}\n\n"
        f"<i>{FORMATS} · up to {MAX_MB} MB and {MAX_VOICE_DURATION} seconds</i>"
    )


def languages_menu(pair: str) -> str:
    return (
        "<b>🌐 Languages</b>\n"
        f"{DIVIDER}\n"
        "<b>Current languages</b>\n"
        f"{pair}\n\n"
        "Choose what you'll speak and what you want to hear."
    )


def help_text() -> str:
    return (
        "<b>❓ Help</b>\n"
        f"{DIVIDER}\n"
        "<b>How it works</b>\n"
        "1. Pick your languages in 🌐 Languages\n"
        "2. Send a voice note or an audio file\n"
        "3. Get the transcript, the translation and a voice note back\n\n"
        "<b>Supported audio</b>\n"
        f"{FORMATS}\n"
        f"Up to {MAX_MB} MB and {MAX_VOICE_DURATION} seconds per file.\n\n"
        "<b>Tips</b>\n"
        "• Speak clearly and keep background noise low\n"
        "• Tap 🔁 under a result to translate the same recording into another language\n"
        "• Tap ⇄ to swap languages for your next recording\n\n"
        "<b>Commands</b>\n"
        "/start · /languages · /history · /plan · /help"
    )


def plan(status: dict, now: datetime) -> str:
    premium = status["plan"] == "premium"
    total = status["max_requests"]
    used = status["used_requests"]
    remaining = status["remaining_requests"]
    bar, percent = usage_bar(remaining, total)

    lines = ["<b>📊 My Plan</b>", DIVIDER, f"<b>Plan:</b> {'Premium' if premium else 'Free'}"]

    if premium and status["expires_at"]:
        try:
            expires = datetime.fromisoformat(status["expires_at"]).astimezone(UTC)
            days_left = max(0, (expires - now).days)
            lines.append(f"<b>Valid until:</b> {expires:%b %d, %Y} ({days_left} days left)")
        except ValueError:
            pass

    minutes = RATE_LIMIT_WINDOW // 60

    lines += [
        "",
        f"<b>Usage</b> · per {minutes} minutes",
        f"<code>{bar}</code>  {percent}% remaining",
        f"{used} of {total} used · {remaining} left",
        "",
    ]

    if status["resets_in"]:
        lines.append(f"<b>Next slot frees up in</b> {format_duration(status['resets_in'])}")
    else:
        lines.append("Your quota is completely free right now.")

    lines += ["", f"<i>Updated {now:%H:%M:%S} UTC</i>"]

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Language selector
# ---------------------------------------------------------------------------
def selector(role: str) -> str:
    if role == "retarget":
        return (
            "<b>🔁 Translate to another language</b>\n"
            f"{DIVIDER}\n"
            "Choose the new target language.\n"
            "No need to record again — I'll reuse your saved recording.\n\n"
            "<i>Quick picks are pinned on top. Tap 🔍 to search by name.</i>"
        )

    heading, question = (
        ("Source language", "Which language will you speak?")
        if role == "source"
        else ("Target language", "Which language should I translate into?")
    )

    return (
        f"<b>🌐 {heading}</b>\n"
        f"{DIVIDER}\n"
        f"{question}\n\n"
        "<i>Quick picks are pinned on top. Tap 🔍 to search by name.</i>"
    )


def search_prompt(role: str) -> str:
    return (
        "<b>🔍 Search language</b>\n"
        f"{DIVIDER}\n"
        "Type a language name, for example <i>Ger</i> or <i>Pers</i>.\n"
        "If only one language matches, I'll pick it for you."
    )


def search_results(query: str, count: int) -> str:
    return (
        "<b>🔍 Search language</b>\n"
        f"{DIVIDER}\n"
        f"{count} matches for “{escape(query)}”. Tap one, or type another name."
    )


def search_empty(query: str) -> str:
    return (
        "<b>🔍 Search language</b>\n"
        f"{DIVIDER}\n"
        f"No language matches “{escape(query)}”.\n"
        "Check the spelling and try again."
    )


def search_notice(message: str) -> str:
    return f"<b>🔍 Search language</b>\n{DIVIDER}\n{escape(message)}\nType another name to keep searching."


# ---------------------------------------------------------------------------
# Progress, results, history
# ---------------------------------------------------------------------------
STEPS = {
    1: ("⏳", "Downloading audio"),
    2: ("🎧", "Transcribing speech"),
    3: ("🌐", "Translating text"),
    4: ("🔊", "Generating voice output"),
}


def progress(step: int, pair: str) -> str:
    emoji, label = STEPS[step]
    bar = "▰" * step + "▱" * (len(STEPS) - step)

    return f"{emoji} <b>[{step}/{len(STEPS)}] {label}...</b>\n<code>{bar}</code>\n\n<i>{pair}</i>"


def queue(pair: str) -> str:
    return f"⏳ <b>Waiting in line...</b>\nYour audio starts in a moment.\n\n<i>{pair}</i>"


def result_card(
    record: dict, catalog: list[dict], next_pair: str | None = None, footer: str | None = None
) -> str:
    pair = pair_label(catalog, record["source_language"], record["target_language"])

    lines = [
        f"<b>{pair}</b>",
        DIVIDER,
        "<b>Original</b>",
        _quote(record["recognized_text"] or ""),
        "<b>Translation</b>",
        _quote(record["translated_text"] or ""),
    ]

    if footer:
        lines += ["", f"<i>{footer}</i>"]

    if next_pair:
        lines += ["", f"<i>Next recording: {next_pair}</i>"]

    return "\n".join(lines)


def history_list(page: int, pages: int, total: int) -> str:
    noun = "translation" if total == 1 else "translations"

    return (
        "<b>📜 History</b>\n"
        f"{DIVIDER}\n"
        f"{total} {noun} · page {page + 1} of {pages}\n\n"
        "Tap an item to view it or play it again."
    )


def history_empty() -> str:
    return (
        "<b>📜 History</b>\n"
        f"{DIVIDER}\n"
        "Nothing here yet.\n"
        "Your translations will show up after you send your first audio."
    )


def history_detail(record: dict, catalog: list[dict]) -> str:
    when = f"📅 {_date(record['created_at'])}"

    if record["status"] == "completed":
        return result_card(record, catalog, footer=when)

    pair = pair_label(catalog, record["source_language"], record["target_language"])

    if record["status"] == "failed":
        reason = escape(record["error_message"] or "Something went wrong.")
        body = f"⚠️ <b>This translation didn't finish</b>\n{reason}"
    else:
        body = "⏳ <b>This request never finished</b>\nIt was interrupted before a result was ready."

    return f"<b>{pair}</b>\n{DIVIDER}\n{body}\n\n<i>{when}</i>"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
ERRORS = {
    "too_large": (
        "📦",
        "That file is too large",
        f"Audio can be up to {MAX_MB} MB. A shorter recording, or an MP3/OGG export, usually fixes this.",
    ),
    "too_long": (
        "⏱",
        "That recording is too long",
        f"Audio can be up to {MAX_VOICE_DURATION} seconds. Try splitting it into shorter parts.",
    ),
    "unsupported": (
        "🚫",
        "Unsupported file type",
        f"Please send a voice note or an audio file in {FORMATS} format.",
    ),
    "bad_audio": (
        "🎧",
        "We couldn't read that audio",
        "It may be silent, damaged, or in a different language than the one selected. "
        "Check your languages and try another recording.",
    ),
    "timeout": (
        "⏱",
        "The translation took too long",
        "The service is busy right now. Please try again in a moment.",
    ),
    "unavailable": (
        "🔧",
        "Translation service unavailable",
        "I can't reach the translation service right now. Please try again in a few minutes.",
    ),
    "overloaded": (
        "🚦",
        "The service is very busy",
        "Too many requests at the moment. Please wait a little and try again.",
    ),
    "telegram": (
        "📡",
        "Telegram connection problem",
        "I couldn't download your audio. Please try again.",
    ),
    "delivery": (
        "📬",
        "Your translation is ready, but I couldn't send it",
        "It's saved in your history — open it from there.",
    ),
    "expired": (
        "🗂",
        "Original recording not available",
        "The saved audio is no longer available. Please send the audio again.",
    ),
    "busy": (
        "⏳",
        "One at a time, please",
        "Your previous audio is still being processed. I'll be ready for the next one in a moment.",
    ),
    "generic": (
        "😕",
        "Something went wrong",
        "That didn't work as expected. Please try again.",
    ),
}


def error_card(kind: str) -> str:
    emoji, title, hint = ERRORS.get(kind, ERRORS["generic"])

    return f"{emoji} <b>{title}</b>\n{DIVIDER}\n{hint}"


def error_summary(kind: str) -> str:
    """Plain-text reason stored with a failed history row."""
    return ERRORS.get(kind, ERRORS["generic"])[1]


def limit_card(retry_after: int) -> str:
    return (
        "⏳ <b>You've reached your limit</b>\n"
        f"{DIVIDER}\n"
        f"You can translate again in <b>{format_duration(retry_after)}</b>.\n"
        "Open My Plan to see your usage."
    )


UNEXPECTED_ERROR = "😕 <b>Something went wrong</b>\nPlease try again in a moment."
FALLBACK = (
    "🎙️ <b>Send me a voice note or an audio file</b>\n"
    f"{FORMATS} · up to {MAX_MB} MB and {MAX_VOICE_DURATION} seconds.\n\n"
    "Use the menu to change languages or see your history."
)
HISTORY_DELETED = "🗑 Your saved texts have been deleted."


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------
def stats(data: dict, health: dict, disk_mb: float, catalog: list[dict], now: datetime) -> str:
    if health["ok"]:
        extra = f" · {health['languages']} languages" if health.get("languages") else ""
        api = f"🟢 Online · {health['latency_ms']} ms{extra}"
    else:
        api = f"🔴 Unreachable ({escape(health['reason'])})"

    lines = [
        "<b>📈 Admin Dashboard</b>",
        DIVIDER,
        "<b>Users</b>",
        f"Total: <b>{data['users']}</b> · Premium: {data['premium']}",
        f"Active 24h: {data['active_24h']} · 7 days: {data['active_7d']}",
        "",
        "<b>Translations</b>",
        f"Total: <b>{data['total']}</b> · last 24h: {data['last_24h']}",
        f"Completed {data['completed']} · Failed {data['failed']} · Unfinished {data['processing']}",
        "",
        "<b>Top language pairs</b>",
    ]

    if data["pairs"]:
        for index, (source, target, count) in enumerate(data["pairs"], start=1):
            lines.append(f"{index}. {escape(pair_label(catalog, source, target))} — {count}")
    else:
        lines.append("No completed translations yet.")

    lines += [
        "",
        "<b>API health</b>",
        api,
        "",
        f"<b>Saved audio</b> {disk_mb:.1f} MB",
        f"<i>Updated {now:%H:%M:%S} UTC</i>",
    ]

    return "\n".join(lines)
