from __future__ import annotations

import os
import re
import unicodedata

MAX_FILENAME_BYTES = 255
_MAX_EXTENSION_LENGTH = 15

# Extensions that are clear enough to treat as a chosen extension in a batch format.
# Other endings, such as ".1080p" or ".S01E01", get the old file extension added.
KNOWN_EXTENSIONS = frozenset(
    {
        "mkv", "mp4", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
        "ts", "m2ts", "3gp", "ogv", "rmvb", "mp3", "m4a", "aac", "flac", "wav",
        "ogg", "opus", "wma", "ape", "mka", "srt", "ass", "ssa", "vtt", "sub",
        "idx", "sup", "pdf", "txt", "doc", "docx", "xls", "xlsx", "ppt", "pptx",
        "epub", "mobi", "cbz", "cbr", "zip", "rar", "7z", "tar", "gz", "bz2",
        "xz", "iso", "apk", "exe", "msi", "bin", "json", "csv", "xml", "jpg",
        "jpeg", "png", "gif", "webp", "bmp", "tiff", "svg",
    }
)


class InvalidFileName(ValueError):
    """Raised when the user's new file name cannot be used."""


def original_extension(name: str) -> str:
    """Return a simple, safe extension such as '.mkv', or an empty string."""
    base = re.split(r"[/\\]", name.strip())[-1].strip()
    extension = os.path.splitext(base)[1]
    if not extension or len(extension) > _MAX_EXTENSION_LENGTH + 1:
        return ""
    if not re.fullmatch(r"\.[A-Za-z0-9]+", extension):
        return ""
    return extension


def temp_extension(name: str) -> str:
    """Return the extension to use for the temporary download file."""
    return original_extension(name)


def has_known_extension(name: str) -> bool:
    """Return True when the name ends with a common file extension."""
    extension = os.path.splitext(name.rstrip(". "))[1].lower().lstrip(".")
    return extension in KNOWN_EXTENSIONS


def clean_file_name(raw_name: str) -> str:
    """Clean user input and return a safe base file name."""
    if not isinstance(raw_name, str):
        raise InvalidFileName("Send the new name as text.")

    name = unicodedata.normalize("NFC", raw_name).strip()
    if not name:
        raise InvalidFileName("The file name cannot be empty.")

    # Keep only the last path part. This removes folder paths from the name.
    name = re.split(r"[/\\]", name)[-1]
    # Remove non-whitespace control characters. Whitespace controls become spaces.
    name = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    # Windows does not allow names that end with a dot or a space.
    name = name.rstrip(". ")

    if not name or name in {".", ".."}:
        raise InvalidFileName("That is not a valid file name.")

    return name


def ensure_valid_length(name: str) -> None:
    if len(name.encode("utf-8")) > MAX_FILENAME_BYTES:
        raise InvalidFileName("The file name is too long. Shorten it and try again.")


def prepare_file_name(raw_name: str, original_name: str) -> str:
    """Turn user input into a safe file name, keeping the old extension if needed."""
    name = clean_file_name(raw_name)

    if not os.path.splitext(name)[1]:
        name += original_extension(original_name)

    ensure_valid_length(name)
    return name


def _base_name(name: str) -> str:
    return re.split(r"[/\\]", name.strip())[-1].strip()


def caption_for_rename(
    caption: str | None, original_name: str, final_name: str
) -> tuple[str, bool]:
    """Make the caption show the new file name.

    If the caption shows the old file name, replace it with the new name.
    If the caption shows other text, use the new file name without extension
    as the caption. An empty caption stays empty. Return the caption to use
    and True when the text changed.
    """
    if not caption:
        return caption or "", False
    old_base = _base_name(original_name)
    new_base = _base_name(final_name)
    old_stem = os.path.splitext(old_base)[0]
    new_stem = os.path.splitext(new_base)[0]
    if not old_stem or not new_stem or old_stem == new_stem:
        return caption, False
    # Change a full old name (with extension) first, then the name alone.
    updated = caption
    for old, new in ((old_base, new_base), (old_stem, new_stem)):
        if not old:
            continue
        pattern = re.compile(re.escape(old), re.IGNORECASE)
        updated = pattern.sub(lambda _match: new, updated)
    if updated == caption:
        return new_stem, True
    return updated, True
