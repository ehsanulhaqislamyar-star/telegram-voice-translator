from pathlib import Path
from urllib.parse import urljoin, urlsplit

import aiofiles

from api.client import get_api_client
from config import MAX_OUTPUT_SIZE, VOICE2VOICE_API


def _prepare_directory(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _remove_quietly(path: Path) -> None:
    path.unlink(missing_ok=True)


def _is_non_empty_file(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


async def translate_audio(
    file_path: str,
    source_language: str,
    target_language: str,
    output_format: str = "mp3",
    filename: str = "voice.ogg",
    content_type: str = "audio/ogg",
):
    url = "api/translate"

    data = {
        "source_language": source_language,
        "target_language": target_language,
        "output_format": output_format,
    }

    # Read without blocking the event loop (the file is at most ~12 MB).
    async with aiofiles.open(file_path, "rb") as audio_file:
        audio_bytes = await audio_file.read()

    client = get_api_client()

    response = await client.post(
        url,
        data=data,
        files={"file": (filename, audio_bytes, content_type)},
    )

    response.raise_for_status()

    try:
        result = response.json()
    except ValueError as error:
        raise ValueError("Invalid JSON response from API") from error

    required_fields = (
        "recognized_text",
        "translated_text",
        "audio_url",
        "audio_filename",
    )

    if not isinstance(result, dict):
        raise ValueError("Invalid API response format")

    for field in required_fields:
        if not isinstance(result.get(field), str) or not result[field]:
            raise ValueError(f"Missing or invalid API field: {field}")

    return result


async def download_translated_audio(
    audio_url: str,
    destination: str,
):
    base_url = VOICE2VOICE_API.rstrip("/") + "/"
    full_url = urljoin(base_url, audio_url)

    base = urlsplit(base_url)
    target = urlsplit(full_url)

    # Only allow downloads from the configured API host.
    if target.scheme != base.scheme or target.netloc != base.netloc or target.username or target.password:
        raise ValueError("Untrusted audio URL")

    output_path = Path(destination)
    _prepare_directory(output_path)

    client = get_api_client()

    try:
        async with client.stream("GET", full_url) as response:
            response.raise_for_status()

            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_OUTPUT_SIZE:
                raise ValueError("Translated audio exceeds size limit")

            written = 0

            async with aiofiles.open(output_path, "wb") as output_file:
                async for chunk in response.aiter_bytes(64 * 1024):
                    written += len(chunk)

                    if written > MAX_OUTPUT_SIZE:
                        raise ValueError("Translated audio exceeds size limit")

                    await output_file.write(chunk)

    except BaseException:
        # Never leave a partial file behind (also on cancellation), then re-raise.
        _remove_quietly(output_path)
        raise

    if not _is_non_empty_file(output_path):
        _remove_quietly(output_path)
        raise ValueError("Downloaded audio file is empty")

    return output_path
