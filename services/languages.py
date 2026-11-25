
import asyncio
import time

import httpx

from api.client import get_api_client


CACHE_TTL = 3600

_languages_cache = None
_cache_timestamp = 0

_cache_lock = asyncio.Lock()


async def get_supported_languages():
    global _languages_cache, _cache_timestamp

    now = time.monotonic()

    if (
        _languages_cache is not None
        and now - _cache_timestamp < CACHE_TTL
    ):
        return [item.copy() for item in _languages_cache]

    async with _cache_lock:

        # Check cache again after acquiring the lock.
        now = time.monotonic()

        if (
            _languages_cache is not None
            and now - _cache_timestamp < CACHE_TTL
        ):
            return [item.copy() for item in _languages_cache]

        try:
            client = get_api_client()

            response = await client.get("api/languages")
            response.raise_for_status()

            languages = response.json()

            if not isinstance(languages, list) or not languages:
                raise ValueError("Invalid language list from API")

            validated_languages = []
            seen_codes = set()

            for language in languages:
                if not isinstance(language, dict):
                    raise ValueError("Invalid language item")

                name = language.get("name")
                code = language.get("code")

                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or not isinstance(code, str)
                    or not code.strip()
                ):
                    raise ValueError("Invalid language name or code")

                if code in seen_codes:
                    raise ValueError("Duplicate language code")

                seen_codes.add(code)

                validated_languages.append({
                    "name": name,
                    "code": code,
                })

            _languages_cache = validated_languages
            _cache_timestamp = time.monotonic()

            return [item.copy() for item in validated_languages]

        except (httpx.HTTPError, ValueError):
            if _languages_cache is not None:
                return [item.copy() for item in _languages_cache]

            raise RuntimeError(
                "Could not load supported languages"
            ) from None
