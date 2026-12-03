import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


def _int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as error:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from error
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_admin_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise ValueError(f"ADMIN_IDS contains a non-numeric value: {part!r}")
        ids.add(int(part))
    return ids


# ---------------------------------------------------------------------------
# Required settings
# ---------------------------------------------------------------------------
BOT_TOKEN = os.getenv("BOT_TOKEN")
VOICE2VOICE_API = os.getenv("VOICE2VOICE_API")
VOICE2VOICE_API_KEY = os.getenv("VOICE2VOICE_API_KEY", "").strip()

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing!")

if not VOICE2VOICE_API:
    raise ValueError("VOICE2VOICE_API is missing!")

_SECURE_PREFIXES = ("https://", "http://localhost", "http://127.0.0.1")

if not VOICE2VOICE_API.startswith(_SECURE_PREFIXES) and not _bool_env("ALLOW_INSECURE_API"):
    raise ValueError(
        "VOICE2VOICE_API must use https:// (plain http is allowed only for localhost). "
        "Set ALLOW_INSECURE_API=true to override this check at your own risk."
    )

ADMIN_IDS = _parse_admin_ids(os.getenv("ADMIN_IDS", ""))

# ---------------------------------------------------------------------------
# Paths. Defaults are identical to the previous layout, so the existing
# bot.db, downloads/ and logs/ keep being used exactly as before.
# ---------------------------------------------------------------------------
DATABASE_PATH = Path(os.getenv("DATABASE_PATH") or BASE_DIR / "bot.db")
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR") or BASE_DIR / "downloads")
LOG_DIR = Path(os.getenv("LOG_DIR") or BASE_DIR / "logs")

# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------
FREE_LIMIT = _int_env("FREE_REQUEST_LIMIT", 3, minimum=1)
PREMIUM_LIMIT = _int_env("PREMIUM_REQUEST_LIMIT", 30, minimum=1)
RATE_LIMIT_WINDOW = 24 * 60 * 60  # seconds

BURST_WINDOW = 60  # seconds
BURST_MAX_REQUESTS = _int_env("BURST_MAX_REQUESTS", 6, minimum=1)

MAX_FILE_SIZE = 12 * 1024 * 1024  # incoming voice file
MAX_VOICE_DURATION = 60  # seconds
MAX_OUTPUT_SIZE = 20 * 1024 * 1024  # translated audio returned by the API
MAX_CONCURRENT_JOBS = _int_env("MAX_CONCURRENT_JOBS", 2, minimum=1)

# Seconds before the progress message moves on to the "Translating text" step while the API works.
PROGRESS_STAGE_DELAY = _int_env("PROGRESS_STAGE_DELAY", 4, minimum=1)

# A 'processing' row older than this is shown as "interrupted" in /history.
STALE_PROCESSING_SECONDS = 15 * 60

# ---------------------------------------------------------------------------
# Retention. EVERYTHING DEFAULTS TO "KEEP FOREVER": nothing that the bot has
# saved (database rows, voice files, translated audio) is ever removed unless
# you explicitly opt in below.
# ---------------------------------------------------------------------------
AUDIO_RETENTION_DAYS = _int_env("AUDIO_RETENTION_DAYS", 0)  # 0 = keep forever
HISTORY_RETENTION_DAYS = _int_env("HISTORY_RETENTION_DAYS", 0)  # 0 = keep forever
ENABLE_DELETE_HISTORY = _bool_env("ENABLE_DELETE_HISTORY", False)
DOWNLOADS_WARN_MB = _int_env("DOWNLOADS_WARN_MB", 1024, minimum=1)

# Log rotation (keeps up to LOG_MAX_BYTES * (LOG_BACKUP_COUNT + 1) on disk).
LOG_MAX_BYTES = _int_env("LOG_MAX_BYTES", 10_000_000, minimum=1024)
LOG_BACKUP_COUNT = _int_env("LOG_BACKUP_COUNT", 20)
