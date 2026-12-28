from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import Any

from .storage import Storage

log = logging.getLogger(__name__)

# Telegram rejects thumbnails larger than 200 KB.
MAX_THUMBNAIL_BYTES = 200 * 1024


class ThumbnailStore:
    """One custom thumbnail image for each user, kept on disk.

    Each user has at most one thumbnail file: <directory>/<user_id>.jpg.
    When MongoDB is on, the image bytes are also saved there, so the
    thumbnail comes back after a restart with a temporary disk.
    """

    def __init__(
        self, directory: str | os.PathLike[str] | None, storage: Storage | None = None
    ) -> None:
        self._directory = Path(directory) if directory else None
        self._storage = storage if storage is not None and storage.is_mongo else None

    def _mongo_store(self, user_id: int) -> Any:
        return self._storage.store(f"thumbnail_{user_id}", None, "thumbnail")

    def path_for(self, user_id: int) -> str | None:
        """Return the thumbnail path for a user, or None if none is set."""
        if self._directory is None:
            return None
        path = self._directory / f"{user_id}.jpg"
        try:
            if path.is_file() and path.stat().st_size > 0:
                return str(path)
        except OSError:
            return None
        if self._storage is None:
            return None
        data = self._mongo_store(user_id).load()
        if isinstance(data, (bytes, bytearray)) and data:
            try:
                self._directory.mkdir(parents=True, exist_ok=True)
                path.write_bytes(bytes(data))
                return str(path)
            except OSError:
                log.warning("Could not save the thumbnail for user %s.", user_id)
        return None

    def has(self, user_id: int) -> bool:
        return self.path_for(user_id) is not None

    def save(self, user_id: int, source_path: str) -> bool:
        """Copy an image file and make it the user's thumbnail."""
        if self._directory is None:
            return False
        target = self._directory / f"{user_id}.jpg"
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            temp_path = target.with_name(target.name + ".tmp")
            shutil.copyfile(source_path, temp_path)
            os.replace(temp_path, target)
        except OSError:
            log.warning("Could not save the thumbnail for user %s.", user_id)
            return False
        if self._storage is not None:
            try:
                data = target.read_bytes()
            except OSError:
                data = b""
            if not data or not self._mongo_store(user_id).save(data):
                log.warning("Could not save the thumbnail for user %s to MongoDB.", user_id)
        return True

    def remove(self, user_id: int) -> bool:
        """Delete the user's thumbnail. Return False if none was set."""
        if self._directory is None:
            return False
        target = self._directory / f"{user_id}.jpg"
        removed = False
        try:
            target.unlink()
            removed = True
        except FileNotFoundError:
            pass
        except OSError:
            log.warning("Could not remove the thumbnail for user %s.", user_id)
        if self._storage is not None:
            if self._mongo_store(user_id).delete():
                removed = True
        return removed
