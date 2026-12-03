import asyncio
import logging
import shutil
from pathlib import Path

from config import DOWNLOAD_DIR, MAX_FILE_SIZE

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {"wav", "mp3", "ogg", "oga", "opus", "m4a"}

MIME_BY_EXTENSION = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/ogg",
    "m4a": "audio/mp4",
}

EXTENSION_BY_MIME = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/opus": "opus",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/m4a": "m4a",
}

FFMPEG = shutil.which("ffmpeg")


class MediaError(Exception):
    """A problem with the user's media that has a friendly error card (see ui.texts.ERRORS)."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def extension_for(file_name: str | None, mime_type: str | None) -> str | None:
    """The audio extension of an upload, or None if it is not a supported format."""
    if file_name and "." in file_name:
        extension = file_name.rsplit(".", 1)[1].lower()
        if extension in ALLOWED_EXTENSIONS:
            return extension

    if mime_type:
        return EXTENSION_BY_MIME.get(mime_type.lower())

    return None


def mime_for(extension: str) -> str:
    return MIME_BY_EXTENSION.get(extension.lower(), "application/octet-stream")


def verify_download(path: Path) -> None:
    if not path.is_file():
        raise MediaError("telegram")

    size = path.stat().st_size

    if size == 0:
        # An empty file holds no audio, so removing it loses nothing.
        path.unlink(missing_ok=True)
        raise MediaError("bad_audio")

    if size > MAX_FILE_SIZE:
        raise MediaError("too_large")


def verify_output(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError("Translated audio file was not created")


def remove_file(path: Path) -> None:
    path.unlink(missing_ok=True)


def _first_match(pattern: str) -> Path | None:
    if not DOWNLOAD_DIR.is_dir():
        return None

    matches = sorted(DOWNLOAD_DIR.glob(pattern))

    return matches[-1] if matches else None


async def find_saved_input(translation_id: int) -> Path | None:
    """The saved recording of a translation (files are named <id>_in_*)."""
    return await asyncio.to_thread(_first_match, f"{int(translation_id)}_in_*")


async def find_saved_output(translation_id: int) -> Path | None:
    """The saved translated audio of a translation (files are named <id>_out_*.mp3)."""
    return await asyncio.to_thread(_first_match, f"{int(translation_id)}_out_*.mp3")


def _is_ready(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


async def prepare_voice_note(source: Path) -> tuple[Path, bool]:
    """Convert to OGG/OPUS for Telegram's native voice player when ffmpeg is available.

    Returns (path_to_send, is_temporary). Without ffmpeg the original MP3 is returned; Telegram
    still plays MP3 sent with sendVoice as a voice message.
    """
    if FFMPEG is None:
        return source, False

    target = source.parent / f"{source.stem}.voice.ogg"

    try:
        process = await asyncio.create_subprocess_exec(  # noqa: S603
            FFMPEG,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-c:a",
            "libopus",
            "-b:a",
            "32k",
            str(target),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )

        try:
            await asyncio.wait_for(process.wait(), timeout=30)
        except TimeoutError:
            process.kill()
            raise

    except (OSError, TimeoutError):
        logger.warning("ffmpeg conversion failed; sending the original audio", exc_info=True)
        remove_file(target)
        return source, False

    if process.returncode != 0 or not _is_ready(target):
        remove_file(target)
        return source, False

    return target, True
