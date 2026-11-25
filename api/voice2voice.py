
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from config import VOICE2VOICE_API
from api.client import get_api_client


async def translate_audio(
    file_path: str,
    source_language: str,
    target_language: str,
    output_format: str = "mp3",
):
    url = "api/translate"

    data = {
        "source_language": source_language,
        "target_language": target_language,
        "output_format": output_format,
    }

    client = get_api_client()

    with open(file_path, "rb") as audio_file:
        files = {
            "file": (
                "voice.ogg",
                audio_file,
                "audio/ogg",
            )
        }

        response = await client.post(
            url,
            data=data,
            files=files,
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
    if (
        target.scheme != base.scheme
        or target.netloc != base.netloc
        or target.username
        or target.password
    ):
        raise ValueError("Untrusted audio URL")

    output_path = Path(destination)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    client = get_api_client()

    try:
        async with client.stream("GET", full_url) as response:
            response.raise_for_status()

            with output_path.open("wb") as output_file:
                async for chunk in response.aiter_bytes(64 * 1024):
                    output_file.write(chunk)

    except Exception:
        output_path.unlink(missing_ok=True)
        raise

    if not output_path.is_file() or output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)
        raise ValueError("Downloaded audio file is empty")

    return output_path
