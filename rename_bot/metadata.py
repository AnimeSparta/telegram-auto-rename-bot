from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

# Tags a user can set. These are common media tags that ffmpeg can write.
METADATA_FIELDS = (
    "title",
    "artist",
    "album",
    "author",
    "comment",
    "genre",
    "date",
    "copyright",
)
MAX_VALUE_LENGTH = 200
FFMPEG_TIMEOUT_SECONDS = 600

# File types that can hold media tags.
MEDIA_EXTENSIONS = frozenset(
    {
        "mkv", "mka", "mp4", "m4v", "m4a", "m4b", "mov", "avi", "webm", "ts",
        "m2ts", "mpg", "mpeg", "flv", "wmv", "3gp", "ogv", "mp3", "aac", "flac",
        "ogg", "opus", "wav", "wma", "aiff",
    }
)
_MP4_EXTENSIONS = frozenset({"mp4", "m4v", "m4a", "m4b", "mov", "3gp"})
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class InvalidMetadata(ValueError):
    """Raised when the user's metadata input cannot be used."""


def _clean_value(value: str) -> str:
    value = _CONTROL_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


def parse_metadata_text(raw: str) -> dict[str, str]:
    """Parse text like 'title=My Show | artist=Sparta' into tags.

    Return only the tags the user sent. An empty value means remove the tag.
    """
    if not isinstance(raw, str):
        raise InvalidMetadata("Send tags as text.")
    text = raw.strip()
    if not text:
        raise InvalidMetadata("Send tags like: title=My Show | artist=Sparta")
    changes: dict[str, str] = {}
    for part in re.split(r"[|\n]+", text):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise InvalidMetadata(
                f"Use key=value for each tag: {part}\n"
                f"You can use: {', '.join(METADATA_FIELDS)}."
            )
        key, value = part.split("=", 1)
        key = key.strip().lower()
        if key not in METADATA_FIELDS:
            raise InvalidMetadata(
                f"Unknown tag: {key or '(empty)'}\n"
                f"You can use: {', '.join(METADATA_FIELDS)}."
            )
        value = _clean_value(value)
        if len(value) > MAX_VALUE_LENGTH:
            raise InvalidMetadata(
                f"The value for {key} is too long. "
                f"Use {MAX_VALUE_LENGTH} characters or less."
            )
        changes[key] = value
    if not changes:
        raise InvalidMetadata("Send tags like: title=My Show | artist=Sparta")
    return changes


def supports_metadata(name: str) -> bool:
    """Return True when the file type can hold media tags."""
    extension = os.path.splitext(name)[1].lower().lstrip(".")
    return extension in MEDIA_EXTENSIONS


def expand_metadata(tags: dict[str, str], final_name: str) -> dict[str, str]:
    """Replace {name} and {filename} in tag values with the new file name."""
    base = re.split(r"[/\\]", final_name.strip())[-1].strip()
    stem = os.path.splitext(base)[0]
    expanded: dict[str, str] = {}
    for key, value in tags.items():
        if key not in METADATA_FIELDS or not value:
            continue
        text = str(value).replace("{filename}", base).replace("{name}", stem)
        text = _clean_value(text)[:MAX_VALUE_LENGTH]
        if text:
            expanded[key] = text
    return expanded


class MetadataStore:
    """Per-user media tags, saved to a JSON file."""

    def __init__(self, path: str | os.PathLike[str] | None) -> None:
        self._path = Path(path) if path else None
        self._tags: dict[int, dict[str, str]] = {}
        self._load()

    def tags_for(self, user_id: int) -> dict[str, str]:
        return dict(self._tags.get(user_id, {}))

    def has(self, user_id: int) -> bool:
        return bool(self._tags.get(user_id))

    def update(self, user_id: int, changes: dict[str, str]) -> dict[str, str]:
        """Set or remove tags. An empty value removes a tag."""
        current = dict(self._tags.get(user_id, {}))
        for key, value in changes.items():
            if key not in METADATA_FIELDS:
                continue
            if value:
                current[key] = value
            else:
                current.pop(key, None)
        if current:
            self._tags[user_id] = current
        else:
            self._tags.pop(user_id, None)
        self._save()
        return dict(current)

    def clear(self, user_id: int) -> bool:
        """Remove all tags for a user. Return False if none were set."""
        if user_id not in self._tags:
            return False
        self._tags.pop(user_id, None)
        self._save()
        return True

    def _load(self) -> None:
        if self._path is None or not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Could not read the metadata file: %s", self._path)
            return
        if not isinstance(raw, dict):
            log.warning("The metadata file has a wrong format: %s", self._path)
            return
        for raw_user, raw_tags in raw.items():
            try:
                user_id = int(raw_user)
            except (TypeError, ValueError):
                continue
            if user_id <= 0 or not isinstance(raw_tags, dict):
                continue
            tags: dict[str, str] = {}
            for key, value in raw_tags.items():
                if key not in METADATA_FIELDS or not isinstance(value, str):
                    continue
                value = _clean_value(value)[:MAX_VALUE_LENGTH]
                if value:
                    tags[key] = value
            if tags:
                self._tags[user_id] = tags

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                str(user_id): tags for user_id, tags in sorted(self._tags.items())
            }
            text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            temp_path = self._path.with_name(self._path.name + ".tmp")
            temp_path.write_text(text, encoding="utf-8")
            os.replace(temp_path, self._path)
        except OSError:
            log.warning(
                "Could not save the metadata file: %s. The new tags are in "
                "memory only and will be lost on restart.",
                self._path,
            )


def find_ffmpeg() -> str | None:
    """Return the ffmpeg program to use, or None if it is not available."""
    override = os.getenv("FFMPEG_BINARY", "").strip()
    if override:
        if os.path.isfile(override):
            return override
        return shutil.which(override)
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        log.debug("imageio-ffmpeg is not available.", exc_info=True)
        return None
    if exe and os.path.isfile(exe):
        return exe
    return None


def apply_metadata(
    path: str, tags: dict[str, str], ffmpeg: str | None = None
) -> bool:
    """Write tags into a media file without changing its audio or video.

    Return True when the file was updated. On any problem the original file
    stays as it is and this returns False.
    """
    tags = {key: value for key, value in tags.items() if key in METADATA_FIELDS and value}
    if not tags:
        return False
    stem, extension = os.path.splitext(path)
    if extension.lower().lstrip(".") not in MEDIA_EXTENSIONS:
        return False
    binary = ffmpeg or find_ffmpeg()
    if not binary:
        log.warning("ffmpeg is not available, so metadata tags were not added.")
        return False

    out_path = f"{stem}.meta{extension}"
    tag_args: list[str] = []
    for key, value in tags.items():
        tag_args += ["-metadata", f"{key}={value}"]
    movflags = (
        ["-movflags", "use_metadata_tags"]
        if extension.lower().lstrip(".") in _MP4_EXTENSIONS
        else []
    )
    base_cmd = [binary, "-hide_banner", "-loglevel", "error", "-y", "-i", path]
    map_options = (
        ["-map", "0"],
        ["-map", "0:v?", "-map", "0:a?", "-map", "0:s?"],
    )
    for maps in map_options:
        try:
            if os.path.exists(out_path):
                os.remove(out_path)
        except OSError:
            pass
        cmd = base_cmd + maps + ["-c", "copy"] + tag_args + movflags + [out_path]
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=FFMPEG_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("Could not run ffmpeg to add metadata: %s", exc)
            break
        updated = (
            result.returncode == 0
            and os.path.isfile(out_path)
            and os.path.getsize(out_path) > 0
        )
        if updated:
            try:
                os.replace(out_path, path)
                return True
            except OSError:
                log.warning("Could not replace the file after adding metadata.")
                break
        log.info(
            "ffmpeg could not add metadata to %s (exit %s): %s",
            os.path.basename(path),
            result.returncode,
            (result.stderr or "").strip()[-300:],
        )

    try:
        if os.path.exists(out_path):
            os.remove(out_path)
    except OSError:
        pass
    return False
