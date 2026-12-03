import asyncio
import time

import httpx

from api.client import get_api_client

CACHE_TTL = 3600
FAILURE_BACKOFF = 15  # seconds to wait after a failed refresh before retrying
REQUEST_TIMEOUT = httpx.Timeout(10.0)

# The 20 languages the API supports: (code, English name, flag). Used for flags, and as a
# fallback catalog so the menus still work while the API is unreachable.
KNOWN_LANGUAGES = (
    ("en", "English", "🇺🇸"),
    ("fa", "Persian", "🇮🇷"),
    ("ps", "Pashto", "🇦🇫"),
    ("zh", "Chinese", "🇨🇳"),
    ("es", "Spanish", "🇪🇸"),
    ("hi", "Hindi", "🇮🇳"),
    ("ar", "Arabic", "🇸🇦"),
    ("fr", "French", "🇫🇷"),
    ("bn", "Bengali", "🇧🇩"),
    ("pt", "Portuguese", "🇵🇹"),
    ("ru", "Russian", "🇷🇺"),
    ("ur", "Urdu", "🇵🇰"),
    ("id", "Indonesian", "🇮🇩"),
    ("de", "German", "🇩🇪"),
    ("ja", "Japanese", "🇯🇵"),
    ("tr", "Turkish", "🇹🇷"),
    ("vi", "Vietnamese", "🇻🇳"),
    ("ko", "Korean", "🇰🇷"),
    ("it", "Italian", "🇮🇹"),
    ("pl", "Polish", "🇵🇱"),
)

_FLAG_BY_CODE = {code: flag for code, _name, flag in KNOWN_LANGUAGES}
_FLAG_BY_NAME = {name.lower(): flag for _code, name, flag in KNOWN_LANGUAGES}
_NAME_BY_CODE = {code: name for code, name, _flag in KNOWN_LANGUAGES}

_languages_cache: list[dict] | None = None
_cache_timestamp = 0.0
_last_failure: float | None = None

_cache_lock = asyncio.Lock()


def _copy(languages: list[dict]) -> list[dict]:
    return [item.copy() for item in languages]


def _fresh_cache() -> list[dict] | None:
    if _languages_cache is not None and time.monotonic() - _cache_timestamp < CACHE_TTL:
        return _copy(_languages_cache)
    return None


def _stale_or_raise() -> list[dict]:
    if _languages_cache is not None:
        return _copy(_languages_cache)
    raise RuntimeError("Could not load supported languages")


def _validate(languages) -> list[dict]:
    if not isinstance(languages, list) or not languages:
        raise ValueError("Invalid language list from API")

    validated: list[dict] = []
    seen_codes: set[str] = set()

    for language in languages:
        if not isinstance(language, dict):
            raise ValueError("Invalid language item")

        name = language.get("name")
        code = language.get("code")

        if not isinstance(name, str) or not name.strip() or not isinstance(code, str) or not code.strip():
            raise ValueError("Invalid language name or code")

        if code in seen_codes:
            raise ValueError("Duplicate language code")

        seen_codes.add(code)
        validated.append({"name": name, "code": code})

    return validated


async def get_supported_languages():
    global _languages_cache, _cache_timestamp, _last_failure

    cached = _fresh_cache()
    if cached is not None:
        return cached

    async with _cache_lock:
        # Check again after acquiring the lock.
        cached = _fresh_cache()
        if cached is not None:
            return cached

        # Recent failure: do not make every waiting user hit a dead backend.
        if _last_failure is not None and time.monotonic() - _last_failure < FAILURE_BACKOFF:
            return _stale_or_raise()

        try:
            client = get_api_client()

            response = await client.get("api/languages", timeout=REQUEST_TIMEOUT)
            response.raise_for_status()

            validated = _validate(response.json())

        except (httpx.HTTPError, ValueError):
            _last_failure = time.monotonic()
            return _stale_or_raise()

        _languages_cache = validated
        _cache_timestamp = time.monotonic()
        _last_failure = None

        return _copy(validated)


def _base_code(code: str) -> str:
    return code.lower().replace("_", "-").split("-")[0]


def flag_for(code: str, name: str = "") -> str:
    return _FLAG_BY_CODE.get(_base_code(code)) or _FLAG_BY_NAME.get(name.lower()) or "🌐"


def known_name(code: str) -> str | None:
    return _NAME_BY_CODE.get(_base_code(code))


async def get_catalog() -> list[dict]:
    """Languages for the UI: the API list, or the built-in list if the API is unreachable."""
    try:
        return await get_supported_languages()
    except RuntimeError:
        return [{"code": code, "name": name} for code, name, _flag in KNOWN_LANGUAGES]
