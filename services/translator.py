
import uuid
from pathlib import Path

from api.voice2voice import (
    translate_audio,
    download_translated_audio,
)


async def process_voice(
    file_path: str,
    source_language: str,
    target_language: str,
):
    result = await translate_audio(
        file_path=file_path,
        source_language=source_language,
        target_language=target_language,
        output_format="mp3",
    )

    audio_filename = result["audio_filename"]

    # Prevent path traversal using API-provided filenames.
    safe_filename = audio_filename.replace("\\", "/").split("/")[-1]

    if safe_filename in {"", ".", ".."}:
        raise ValueError("Invalid audio filename")

    suffix = Path(safe_filename).suffix.lower()

    if suffix != ".mp3":
        raise ValueError("Unexpected audio format")

    output_filename = f"{uuid.uuid4().hex}{suffix}"

    audio_path = await download_translated_audio(
        audio_url=result["audio_url"],
        destination=str(Path("downloads") / output_filename),
    )

    return {
        "recognized_text": result["recognized_text"],
        "translated_text": result["translated_text"],
        "audio_path": str(audio_path),
    }
