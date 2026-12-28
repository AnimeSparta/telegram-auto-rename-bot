"""Per-user file type for renamed files: auto, file (document) or media."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

MODE_AUTO = "auto"
MODE_DOCUMENT = "document"
MODE_MEDIA = "media"
MODES = (MODE_AUTO, MODE_DOCUMENT, MODE_MEDIA)
DEFAULT_MODE = MODE_AUTO

_ALIASES = {
    "auto": MODE_AUTO,
    "keep": MODE_AUTO,
    "default": MODE_AUTO,
    "file": MODE_DOCUMENT,
    "document": MODE_DOCUMENT,
    "doc": MODE_DOCUMENT,
    "media": MODE_MEDIA,
    "video": MODE_MEDIA,
}

VIDEO_EXTENSIONS = frozenset(
    {
        "mkv", "mp4", "m4v", "mov", "avi", "webm", "ts", "m2ts", "mpg", "mpeg",
        "flv", "wmv", "3gp", "ogv",
    }
)
AUDIO_EXTENSIONS = frozenset(
    {
        "mp3", "m4a", "m4b", "aac", "flac", "ogg", "opus", "wav", "wma", "aiff",
        "mka",
    }
)


def normalize_mode(value: str) -> str | None:
    """Return a valid mode, or None if the text is not a mode."""
    if not isinstance(value, str):
        return None
    return _ALIASES.get(value.strip().lower())


def resolve_kind(mode: str, kind: str, file_name: str) -> str:
    """Choose the Telegram file type for a renamed file.

    ``kind`` is the type of the file the user sent. ``file`` sends every file
    as a document. ``media`` sends a document with a video or audio extension
    as a video or audio file. In other cases the original type stays.
    """
    mode = normalize_mode(mode) or DEFAULT_MODE
    if mode == MODE_DOCUMENT:
        return "document"
    if mode == MODE_MEDIA and kind == "document":
        extension = os.path.splitext(file_name.split("/")[-1].split("\\")[-1])[1]
        extension = extension.lower().lstrip(".")
        if extension in VIDEO_EXTENSIONS:
            return "video"
        if extension in AUDIO_EXTENSIONS:
            return "audio"
    return kind


class OutputModeStore:
    """Per-user file type setting, saved to a JSON file."""

    def __init__(self, path: str | os.PathLike[str] | None) -> None:
        self._path = Path(path) if path else None
        self._modes: dict[int, str] = {}
        self._load()

    def mode_for(self, user_id: int) -> str:
        return self._modes.get(user_id, DEFAULT_MODE)

    def set(self, user_id: int, mode: str) -> str:
        """Save the mode for a user. Return the saved mode."""
        chosen = normalize_mode(mode) or DEFAULT_MODE
        if chosen == DEFAULT_MODE:
            self._modes.pop(user_id, None)
        else:
            self._modes[user_id] = chosen
        self._save()
        return chosen

    def _load(self) -> None:
        if self._path is None or not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Could not read the output mode file: %s", self._path)
            return
        if not isinstance(raw, dict):
            log.warning("The output mode file has a wrong format: %s", self._path)
            return
        for raw_user, raw_mode in raw.items():
            try:
                user_id = int(raw_user)
            except (TypeError, ValueError):
                continue
            mode = normalize_mode(raw_mode) if isinstance(raw_mode, str) else None
            if user_id > 0 and mode and mode != DEFAULT_MODE:
                self._modes[user_id] = mode

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                str(user_id): mode for user_id, mode in sorted(self._modes.items())
            }
            text = json.dumps(data, indent=2) + "\n"
            temp_path = self._path.with_name(self._path.name + ".tmp")
            temp_path.write_text(text, encoding="utf-8")
            os.replace(temp_path, self._path)
        except OSError:
            log.warning(
                "Could not save the output mode file: %s. The new setting is "
                "in memory only and will be lost on restart.",
                self._path,
            )
