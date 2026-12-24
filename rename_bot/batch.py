from __future__ import annotations

import os
import re
import string
import unicodedata

from .filenames import (
    InvalidFileName,
    clean_file_name,
    ensure_valid_length,
    has_known_extension,
    original_extension,
)


class InvalidFormat(ValueError):
    """Raised when a batch naming format or a generated file name is not valid."""


# Patterns are checked in this order. The last pattern is a standalone number.
_EPISODE_PATTERNS = (
    re.compile(r"S\d{1,2}[\s._-]*E(\d{1,4})(?!\d)", re.IGNORECASE),
    re.compile(r"(?<!\d)\d{1,2}x(\d{1,4})(?!\d)", re.IGNORECASE),
    re.compile(
        r"(?:^|[\s._\-\[\(])(?:Episode|EP|E)[\s._-]*(\d{1,4})(?!\d)",
        re.IGNORECASE,
    ),
    re.compile(r"第\s*(\d{1,4})\s*[集话話]"),
    re.compile(r"(?:^|[\s._\-\[\(])(\d{1,3})(?=$|[\s._\-\]\)])"),
)

# A standalone number that is often a resolution or codec value, not an episode.
_STANDALONE_IGNORE = frozenset({264, 265, 360, 480, 540, 576, 720, 1080, 2160})
_EPISODE_FIELDS = frozenset({"episode", "ep"})
_MAX_FORMAT_LENGTH = 200


def extract_episode(name: str) -> int | None:
    """Read an episode number from a file name. Return None if none is found."""
    base = re.split(r"[/\\]", name.strip())[-1].strip()
    stem = os.path.splitext(base)[0]

    for index, pattern in enumerate(_EPISODE_PATTERNS):
        is_last = index == len(_EPISODE_PATTERNS) - 1
        for match in pattern.finditer(stem):
            episode = int(match.group(1))
            if is_last and episode in _STANDALONE_IGNORE:
                continue
            return episode
    return None


def validate_format(fmt: str) -> str:
    """Check the format and return its cleaned form."""
    if not isinstance(fmt, str):
        raise InvalidFormat("Send the format as text.")

    fmt = unicodedata.normalize("NFC", fmt).strip()
    if not fmt:
        raise InvalidFormat("The format cannot be empty.")
    if len(fmt) > _MAX_FORMAT_LENGTH:
        raise InvalidFormat("The format is too long. Use a shorter format.")
    if "/" in fmt or "\\" in fmt:
        raise InvalidFormat("The format cannot contain / or \\ (a folder path).")

    formatter = string.Formatter()
    try:
        parts = list(formatter.parse(fmt))
    except ValueError as exc:
        raise InvalidFormat("The format has broken braces. Check the { and } signs.") from exc

    has_episode = False
    for _, field_name, format_spec, conversion in parts:
        if field_name is None:
            continue
        if field_name not in _EPISODE_FIELDS:
            raise InvalidFormat(
                f"Unknown placeholder {{{field_name}}}. Use {{episode}} or {{ep}}."
            )
        if conversion is not None:
            raise InvalidFormat("Do not add !s, !r or !a after a placeholder.")
        try:
            format(1, format_spec)
        except (TypeError, ValueError) as exc:
            raise InvalidFormat(
                "The number format after the colon is not valid. Example: {episode:02}."
            ) from exc
        has_episode = True

    if not has_episode:
        raise InvalidFormat("The format must include {episode} or {ep}.")

    return fmt


def _name_for_episode(fmt: str, episode: int, original_name: str) -> str:
    try:
        rendered = fmt.format(episode=episode, ep=episode)
    except (ValueError, KeyError, IndexError) as exc:
        raise InvalidFormat("The format is not valid.") from exc

    try:
        name = clean_file_name(rendered)
        if not has_known_extension(name):
            name += original_extension(original_name)
        ensure_valid_length(name)
    except InvalidFileName as exc:
        raise InvalidFormat(str(exc)) from exc

    return name


def _unique_name(name: str, used_stems: set[str]) -> str:
    stem, extension = os.path.splitext(name)
    key = stem.casefold()
    if key not in used_stems:
        used_stems.add(key)
        return name

    counter = 2
    while True:
        candidate_stem = f"{stem} ({counter})"
        candidate_key = candidate_stem.casefold()
        if candidate_key not in used_stems:
            candidate = f"{candidate_stem}{extension}"
            try:
                ensure_valid_length(candidate)
            except InvalidFileName as exc:
                raise InvalidFormat(
                    "A renamed file name is too long. Use a shorter format."
                ) from exc
            used_stems.add(candidate_key)
            return candidate
        counter += 1


def build_batch_names(fmt: str, original_names: list[str]) -> list[str]:
    """Build one new file name for each original file, in the same order."""
    fmt = validate_format(fmt)
    if not original_names:
        raise InvalidFormat("Add at least one file first.")

    names: list[str] = []
    used_stems: set[str] = set()
    for index, original_name in enumerate(original_names, start=1):
        episode = extract_episode(original_name)
        if episode is None:
            episode = index
        name = _name_for_episode(fmt, episode, original_name)
        names.append(_unique_name(name, used_stems))
    return names
