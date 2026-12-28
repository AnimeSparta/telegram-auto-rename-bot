"""Text, progress and status helpers for the rename bot."""
from __future__ import annotations

import asyncio
import logging
import time

from pyrogram import Client
from pyrogram.types import Message

from .metadata import METADATA_FIELDS

log = logging.getLogger(__name__)


def _help_text(max_mb: int, is_owner: bool = False) -> str:
    text = (
        "Send me a file and I will rename it.\n\n"
        "Single file:\n"
        "1. Send a document, video, audio file or animation.\n"
        "2. Reply with the new file name.\n"
        "3. I send back a copy with the new name.\n"
        "If you send many files, I rename 2 files at a time "
        "and keep the rest in a queue.\n\n"
        "Batch:\n"
        "1. Send /batch.\n"
        "2. Send the files, then send /done.\n"
        "3. Send a format with {episode}, for example: My Show S01E{episode:02}.\n"
        "4. I rename each file by its episode number.\n\n"
        "If a new name has no extension, I keep the old one.\n"
        "I change the caption to the new file name. "
        "If the caption shows the old file name, I replace it there.\n"
        "The original files stay in the chat.\n\n"
        "Thumbnail:\n"
        "Send a photo with /thumb as the caption. Or reply /thumb to a photo.\n"
        "I add this thumbnail to each file I rename.\n"
        "Send /delthumb to remove it.\n\n"
        "File type:\n"
        "Send /filetype to choose how I send your files.\n"
        "auto - keep the type you send.\n"
        "file - send every file as a file (document).\n"
        "media - send video and audio files as media.\n"
        "You can also tap User Settings > File Type.\n\n"
        "Metadata:\n"
        "Send /meta to add tags inside your video or audio files.\n"
        "Example: /meta title={name} | artist=Sparta\n"
        "{name} becomes the new file name without extension.\n"
        "{filename} becomes the full new file name.\n"
        "Tags: title, artist, album, author, comment, genre, date, copyright.\n"
        "Send /meta alone to see your tags. Send /delmeta to remove all.\n\n"
        f"Maximum file size: {max_mb} MB per file.\n"
        "Commands: /batch, /done, /cancel, /thumb, /delthumb, "
        "/filetype, /meta, /delmeta, /help."
    )
    if is_owner:
        text += (
            "\n\nOwner commands:\n"
            "/grant USER_ID - give a user access to the bot\n"
            "/allow USER_ID - same as /grant\n"
            "/deny USER_ID - remove a user's access\n"
            "/users - show who can use the bot\n"
            "/shortener - show the short link settings\n"
            "/setshortener vplink YOUR_API_KEY - set the short link\n"
            "/delshortener - turn the short link off"
        )
    return text


def _metadata_status_text(tags: dict[str, str], saved: bool = False) -> str:
    lines: list[str] = []
    if saved:
        lines.extend(["Metadata saved.", ""])
    if tags:
        lines.append("Your metadata tags:")
        for key in METADATA_FIELDS:
            if key in tags:
                lines.append(f"{key}: {tags[key]}")
    else:
        lines.append("You have no metadata tags set.")
    lines.extend(
        [
            "",
            "To set tags, send /meta with key=value pairs.",
            "Example: /meta title={name} | artist=Sparta",
            "Use {name} for the new file name without extension.",
            "Use {filename} for the full new file name.",
            "Tags: " + ", ".join(METADATA_FIELDS) + ".",
            "To remove one tag, send /meta key= (empty value).",
            "To remove all tags, send /delmeta.",
            "Tags go into video and audio files. Other files stay the same.",
        ]
    )
    return "\n".join(lines)


def _batch_start_text(max_mb: int) -> str:
    return (
        "Batch rename started.\n\n"
        "Send the files for this batch. Send /done when you finish. "
        "Send /cancel to stop.\n"
        "Supported: documents, videos, audio files and animations. "
        f"The limit is {max_mb} MB per file."
    )


def _batch_format_prompt(count: int) -> str:
    file_word = "file" if count == 1 else "files"
    return (
        f"Send the naming format for {count} {file_word}.\n\n"
        "Use {episode} or {ep} for the episode number.\n"
        "Example: My Show S01E{episode:02}\n"
        "With this example, episode 1 becomes My Show S01E01.mkv for an .mkv file.\n"
        "Use {episode:02} for two digits.\n\n"
        "I read the episode number from each original file name. "
        "If a file name has no episode number, I use its position in the batch.\n"
        "If the format has no file extension, I keep each old extension.\n"
        "Send /cancel to stop."
    )


def _short_name(name: str, limit: int = 120) -> str:
    shown = " ".join(name.split())
    if len(shown) > limit:
        shown = shown[: limit - 3] + "..."
    return shown


def _format_size(size: int) -> str:
    value = float(max(size, 0))
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _progress_bar(percent: int, width: int = 10) -> str:
    filled = round(width * min(max(percent, 0), 100) / 100)
    return "[" + "\u2588" * filled + "\u2591" * (width - filled) + "]"


class _ProgressBoard:
    """Shows download and upload progress in one status message."""

    throttle_seconds = 1.5

    def __init__(self, status: Message | None = None, header: str = "") -> None:
        self._status = status
        self._header = header
        self._lines: dict[str, str] = {}
        self._last_edit = 0.0
        self._lock = asyncio.Lock()

    def attach(self, status: Message | None, header: str) -> None:
        self._status = status
        self._header = header

    async def set_header(self, text: str) -> None:
        self._header = text
        await self._push(force=True)

    async def update(self, key: str, line: str, force: bool = False) -> None:
        first = key not in self._lines
        if not first and self._lines.get(key) == line:
            return
        self._lines[key] = line
        await self._push(force=force or first)

    async def clear(self, key: str) -> None:
        if key in self._lines:
            del self._lines[key]
            await self._push(force=True)

    def _render(self) -> str:
        lines = [self._header] if self._header else []
        if self._lines:
            if lines:
                lines.append("")
            lines.extend(self._lines.values())
        return "\n".join(lines)

    async def _push(self, force: bool = False) -> None:
        if self._status is None:
            return
        now = time.monotonic()
        if not force and now - self._last_edit < self.throttle_seconds:
            return
        text = self._render()
        if not text:
            return
        self._last_edit = now
        async with self._lock:
            await _edit_status(self._status, text)


def _progress_callback(
    board: _ProgressBoard, key: str, action: str, name: str
):
    state = {"started": False}

    async def progress(current: int, total: int) -> None:
        try:
            current = int(current or 0)
            total = int(total or 0)
            if total > 0:
                percent = min(100, current * 100 // total)
                line = (
                    f"{action} {name}\n"
                    f"{_progress_bar(percent)} {percent}% "
                    f"({_format_size(current)} / {_format_size(total)})"
                )
                done = current >= total
            else:
                line = f"{action} {name} ({_format_size(current)})"
                done = False
            first = not state["started"]
            state["started"] = True
            # Show the first update at once, then follow the timer.
            await board.update(key, line, force=first or done)
        except Exception:
            log.debug("Could not update the progress bar.", exc_info=True)

    return progress


def _database_caption(
    final_name: str,
    original_name: str,
    user,
    kind: str,
    size: int = 0,
    now: float | None = None,
) -> str:
    """Build the caption for a renamed file in the database channel."""
    if user is None:
        who = "Unknown"
        user_id = "?"
    else:
        user_id = str(getattr(user, "id", "?") or "?")
        first = (getattr(user, "first_name", "") or "").strip()
        last = (getattr(user, "last_name", "") or "").strip()
        name = " ".join(part for part in (first, last) if part)
        username = (getattr(user, "username", "") or "").strip()
        if username:
            handle = f"@{username}"
            who = f"{name} ({handle})" if name else handle
        else:
            who = name or "Unknown"
    stamp = time.strftime(
        "%Y-%m-%d %H:%M UTC", time.gmtime(time.time() if now is None else now)
    )
    lines = [
        "Renamed file",
        "",
        f"New name: {_short_name(final_name, 120)}",
        f"Old name: {_short_name(original_name, 120)}",
        f"User: {who}",
        f"User ID: {user_id}",
        f"Type: {kind}",
    ]
    if size > 0:
        lines.append(f"Size: {_format_size(size)}")
    lines.append(f"Time: {stamp}")
    return "\n".join(lines)


def _single_prompt_text(original_name: str) -> str:
    return (
        f"Current name: {_short_name(original_name)}\n\n"
        "Reply with the new file name.\n"
        "If you do not add an extension, I keep the old one.\n"
        "For many files, send /batch first.\n"
        "Send /cancel to stop."
    )


async def _edit_status(status: Message | None, text: str) -> None:
    if status is None:
        return
    try:
        await status.edit_text(text)
    except Exception:
        log.warning("Could not edit the status message.", exc_info=True)


async def _replace_status(message: Message, status: Message | None, text: str) -> None:
    if status is not None:
        try:
            await status.edit_text(text)
            return
        except Exception:
            log.debug("Could not edit the status message.", exc_info=True)
    try:
        await message.reply_text(text)
    except Exception:
        log.debug("Could not send a status message.", exc_info=True)


async def _delete_messages(client: Client, chat_id: int, *message_ids: int | None) -> None:
    ids = [message_id for message_id in message_ids if message_id]
    if not ids:
        return
    try:
        await client.delete_messages(chat_id, ids)
    except Exception:
        log.debug("Could not delete bot messages.", exc_info=True)
