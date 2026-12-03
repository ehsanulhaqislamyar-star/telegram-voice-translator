import asyncio
import logging
import time
from pathlib import Path

from config import (
    AUDIO_RETENTION_DAYS,
    DOWNLOAD_DIR,
    DOWNLOADS_WARN_MB,
    HISTORY_RETENTION_DAYS,
)
from database import purge_old_texts

logger = logging.getLogger(__name__)

SWEEP_INTERVAL = 3600  # seconds


def maintenance_enabled() -> bool:
    """True only if the owner explicitly opted in to any kind of cleanup."""
    return AUDIO_RETENTION_DAYS > 0 or HISTORY_RETENTION_DAYS > 0


def directory_size(directory: Path) -> int:
    total = 0

    if not directory.is_dir():
        return total

    for path in directory.iterdir():
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:
            logger.warning("Could not stat %s", path, exc_info=True)

    return total


def log_download_usage() -> None:
    size_mb = directory_size(DOWNLOAD_DIR) / (1024 * 1024)
    logger.info("Saved audio in %s uses %.1f MB", DOWNLOAD_DIR, size_mb)

    if AUDIO_RETENTION_DAYS == 0 and size_mb > DOWNLOADS_WARN_MB:
        logger.warning(
            "Saved audio exceeds %d MB and nothing is ever deleted (AUDIO_RETENTION_DAYS=0). "
            "Make sure the disk has room, or move DOWNLOAD_DIR to a larger volume.",
            DOWNLOADS_WARN_MB,
        )


def delete_old_files(directory: Path, max_age_days: int) -> int:
    cutoff = time.time() - max_age_days * 86400
    removed = 0

    if not directory.is_dir():
        return removed

    for path in directory.iterdir():
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
                removed += 1
        except OSError:
            logger.exception("Could not remove old file: %s", path)

    return removed


async def maintenance_loop() -> None:
    while True:
        try:
            if AUDIO_RETENTION_DAYS > 0:
                removed = await asyncio.to_thread(delete_old_files, DOWNLOAD_DIR, AUDIO_RETENTION_DAYS)
                if removed:
                    logger.info("Removed %d audio files older than %d days", removed, AUDIO_RETENTION_DAYS)

            if HISTORY_RETENTION_DAYS > 0:
                cleared = await purge_old_texts(HISTORY_RETENTION_DAYS)
                if cleared:
                    logger.info("Cleared stored texts of %d old history rows", cleared)

        except Exception:
            logger.exception("Maintenance run failed")

        await asyncio.sleep(SWEEP_INTERVAL)
