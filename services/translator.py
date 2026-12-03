import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from api.voice2voice import (
    download_translated_audio,
    translate_audio,
)
from config import DOWNLOAD_DIR
from services.audio import mime_for


async def process_voice(
    file_path: str,
    source_language: str,
    target_language: str,
    translation_id: int = 0,
    on_stage: Callable[[str], Awaitable[None]] | None = None,
):
    extension = Path(file_path).suffix.lstrip(".").lower() or "ogg"

    result = await translate_audio(
        file_path=file_path,
        source_language=source_language,
        target_language=target_language,
        output_format="mp3",
        filename=f"audio.{extension}",
        content_type=mime_for(extension),
    )

    # The API-provided filename is never used as a path. We only check the
    # format and always store the file under our own name.
    if not result["audio_filename"].lower().endswith(".mp3"):
        raise ValueError("Unexpected audio format")

    # Texts and audio are ready on the API side: the last visible step is fetching the audio.
    if on_stage is not None:
        await on_stage("generating")

    output_path = DOWNLOAD_DIR / f"{translation_id}_out_{uuid.uuid4().hex[:8]}.mp3"

    audio_path = await download_translated_audio(
        audio_url=result["audio_url"],
        destination=str(output_path),
    )

    return {
        "recognized_text": result["recognized_text"],
        "translated_text": result["translated_text"],
        "audio_path": str(audio_path),
    }
