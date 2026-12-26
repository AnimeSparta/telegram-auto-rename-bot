from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import threading
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from pyrogram.types import ForceReply, Message

from .access import AccessStore
from .batch import InvalidFormat, build_batch_names
from .config import ConfigError, Settings, load_settings
from .filenames import (
    InvalidFileName,
    caption_for_rename,
    prepare_file_name,
    temp_extension,
)
from .state import (
    COLLECTING,
    MAX_ACTIVE_FILES,
    WAITING_FORMAT,
    BatchFile,
    BatchSession,
    BatchStore,
    PendingFile,
    PendingQueue,
)
from .thumbnails import MAX_THUMBNAIL_BYTES, ThumbnailStore

log = logging.getLogger(__name__)

SUPPORTED_KINDS = ("animation", "video", "audio", "document")

NETWORK_TIMEOUT_SECONDS = 60
NETWORK_RETRIES = 3
DOWNLOAD_ATTEMPTS = 3


def _use_longer_network_timeouts() -> None:
    """Give slow networks more time before a Telegram request fails."""
    from pyrogram.session import Session

    original_invoke = Session.invoke
    if getattr(original_invoke, "_rename_bot_patch", False):
        return

    async def invoke(
        self,
        query,
        retries: int = NETWORK_RETRIES,
        timeout: float = NETWORK_TIMEOUT_SECONDS,
        sleep_threshold: float = Session.SLEEP_THRESHOLD,
    ):
        return await original_invoke(
            self, query, retries, timeout, sleep_threshold
        )

    invoke._rename_bot_patch = True
    Session.invoke = invoke


class RenameFailed(Exception):
    """A rename error whose message is safe to show to the user."""


class _UserLocks:
    def __init__(self) -> None:
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def for_user(self, user_id: int) -> asyncio.Lock:
        return self._locks[user_id]


class _ActiveRenames:
    def __init__(self) -> None:
        self._counts: dict[int, int] = defaultdict(int)

    def add(self, user_id: int) -> None:
        self._counts[user_id] += 1

    def remove(self, user_id: int) -> None:
        count = self._counts.get(user_id, 0) - 1
        if count > 0:
            self._counts[user_id] = count
        else:
            self._counts.pop(user_id, None)

    def any(self, user_id: int) -> bool:
        return self._counts.get(user_id, 0) > 0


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
        "I keep the caption. If the caption shows the old file name, "
        "I change it to the new name.\n"
        "The original files stay in the chat.\n\n"
        "Thumbnail:\n"
        "Send a photo with /thumb as the caption. Or reply /thumb to a photo.\n"
        "I add this thumbnail to each file I rename.\n"
        "Send /delthumb to remove it.\n\n"
        f"Maximum file size: {max_mb} MB per file.\n"
        "Commands: /batch, /done, /cancel, /thumb, /delthumb, /help."
    )
    if is_owner:
        text += (
            "\n\nOwner commands:\n"
            "/grant USER_ID - give a user access to the bot\n"
            "/allow USER_ID - same as /grant\n"
            "/deny USER_ID - remove a user's access\n"
            "/users - show who can use the bot"
        )
    return text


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


def _single_prompt_text(original_name: str) -> str:
    return (
        f"Current name: {_short_name(original_name)}\n\n"
        "Reply with the new file name.\n"
        "If you do not add an extension, I keep the old one.\n"
        "For many files, send /batch first.\n"
        "Send /cancel to stop."
    )


def _get_media(message: Message) -> tuple[str | None, object | None, str]:
    for kind in SUPPORTED_KINDS:
        media = getattr(message, kind, None)
        if media is not None:
            return kind, media, getattr(media, "file_name", None) or ""
    return None, None, ""


async def _load_source(
    client: Client, chat_id: int, message_id: int
) -> tuple[Message, str, object]:
    # Fetch the message again to get a fresh file reference.
    source = await client.get_messages(chat_id, message_id)
    if not source or getattr(source, "id", None) is None:
        raise RenameFailed("I could not open the saved file. Send it again.")

    kind, media, _ = _get_media(source)
    if kind is None or media is None:
        raise RenameFailed("I could not open the saved file. Send it again.")

    return source, kind, media


async def _download_and_send(
    client: Client,
    source: Message,
    kind: str,
    media: object,
    final_name: str,
    original_name: str,
    chat_id: int,
    board: _ProgressBoard,
    key: str,
    thumbnail_path: str | None = None,
) -> None:
    shown_name = _short_name(final_name, 48)
    with tempfile.TemporaryDirectory(prefix="tg-rename-") as temp_dir:
        download_path = os.path.join(
            temp_dir, "source" + temp_extension(original_name)
        )
        expected_size = int(getattr(media, "file_size", 0) or 0)
        downloaded = None
        for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
            if attempt == 1:
                line = f"Downloading {shown_name}..."
            else:
                line = (
                    f"Retrying download ({attempt}/{DOWNLOAD_ATTEMPTS}): "
                    f"{shown_name}..."
                )
            await board.update(key, line, force=True)
            downloaded = await client.download_media(
                source,
                file_name=download_path,
                progress=_progress_callback(
                    board, key, "Downloading", shown_name
                ),
            )
            size = 0
            if downloaded and os.path.isfile(str(downloaded)):
                size = os.path.getsize(str(downloaded))
            if size > 0 and (expected_size == 0 or size >= expected_size):
                break
            log.warning(
                "Download attempt %s of %s failed for %s (got %s bytes of %s).",
                attempt,
                DOWNLOAD_ATTEMPTS,
                original_name,
                size,
                expected_size,
            )
            downloaded = None
            if attempt < DOWNLOAD_ATTEMPTS:
                await asyncio.sleep(2)
        if downloaded is None:
            raise RenameFailed("The download failed. Send the file again.")

        original_caption = str(source.caption) if source.caption else ""
        caption, caption_changed = caption_for_rename(
            original_caption, original_name, final_name
        )
        caption_entities = None
        if caption and not caption_changed:
            caption_entities = (
                getattr(source, "caption_entities", None)
                or getattr(source.caption, "entities", None)
                or None
            )
        common = {
            "chat_id": chat_id,
            "caption": caption,
            "caption_entities": caption_entities,
            "file_name": final_name,
            "thumb": thumbnail_path,
            "reply_to_message_id": source.id,
            "progress": _progress_callback(board, key, "Uploading", shown_name),
        }

        if kind == "document":
            sent = await client.send_document(document=str(downloaded), **common)
        elif kind == "video":
            sent = await client.send_video(
                video=str(downloaded),
                duration=media.duration or 0,
                width=media.width or 0,
                height=media.height or 0,
                supports_streaming=True,
                **common,
            )
        elif kind == "audio":
            sent = await client.send_audio(
                audio=str(downloaded),
                duration=media.duration or 0,
                performer=media.performer,
                title=media.title,
                **common,
            )
        else:
            sent = await client.send_animation(
                animation=str(downloaded),
                duration=media.duration or 0,
                width=media.width or 0,
                height=media.height or 0,
                **common,
            )

        if sent is None:
            raise RenameFailed(
                "Telegram did not accept the file. Send it again and try once more."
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


def create_app(settings: Settings) -> Client:
    app = Client(
        "auto_rename_bot",
        api_id=settings.api_id,
        api_hash=settings.api_hash,
        bot_token=settings.bot_token,
        in_memory=True,
    )
    queue = PendingQueue()
    batches = BatchStore()
    locks = _UserLocks()
    active_renames = _ActiveRenames()
    access = AccessStore(settings.owner_id, settings.access_file)
    thumbs = ThumbnailStore(settings.thumbnail_dir)
    help_text = _help_text(settings.max_file_size_mb)
    owner_help_text = _help_text(settings.max_file_size_mb, is_owner=True)

    async def is_allowed(message: Message) -> bool:
        user = message.from_user
        if user is not None and access.is_allowed(user.id):
            return True
        user_line = f"Your ID: {user.id}" if user is not None else ""
        await message.reply_text(
            "This bot is private. Send this ID to the owner to ask for access.\n"
            + user_line
        )
        return False

    async def prompt_next_file(
        client: Client, user_id: int, chat_id: int
    ) -> PendingFile | None:
        """Ask for a name for the first waiting file if a prompt slot is free."""
        pending = queue.next_for_prompt(user_id)
        if pending is None:
            return None
        try:
            prompt = await client.send_message(
                chat_id,
                _single_prompt_text(pending.original_name),
                reply_to_message_id=pending.message_id,
                reply_markup=ForceReply(placeholder="New file name"),
            )
        except Exception:
            log.exception("Could not send the name prompt for user %s.", user_id)
            return None
        return queue.set_prompt(user_id, pending, prompt.id)

    async def rename_and_send(
        client: Client,
        name_message: Message,
        pending: PendingFile,
        final_name: str,
    ) -> None:
        user_id = name_message.from_user.id
        chat_id = name_message.chat.id
        status: Message | None = None
        board = _ProgressBoard()
        active_renames.add(user_id)

        try:
            try:
                status = await name_message.reply_text("Renaming your file...")
                board.attach(status, "Renaming your file...")
                source, kind, media = await _load_source(
                    client, pending.chat_id, pending.message_id
                )
                await _download_and_send(
                    client,
                    source,
                    kind,
                    media,
                    final_name,
                    pending.original_name,
                    chat_id,
                    board,
                    "file",
                    thumbnail_path=thumbs.path_for(user_id),
                )
            except FloodWait as exc:
                log.warning(
                    "FloodWait for %s seconds while renaming a file.", exc.value
                )
                queue.pop_if(user_id, pending)
                await _replace_status(
                    name_message,
                    status,
                    f"Telegram asked me to wait {exc.value} seconds. "
                    "Send the file again after that.",
                )
            except RenameFailed as exc:
                log.info("Rename failed for user %s: %s", user_id, exc)
                queue.pop_if(user_id, pending)
                await _replace_status(name_message, status, str(exc))
            except Exception:
                log.exception(
                    "Unexpected error while renaming a file for user %s", user_id
                )
                queue.pop_if(user_id, pending)
                await _replace_status(
                    name_message,
                    status,
                    "I could not rename this file. Send it again and try once more.",
                )
            else:
                queue.pop_if(user_id, pending)
                await _delete_messages(
                    client,
                    chat_id,
                    status.id if status else None,
                    pending.prompt_message_id,
                )
        finally:
            active_renames.remove(user_id)
            # Ask for the name of the next queued file, if any.
            await prompt_next_file(client, user_id, chat_id)

    async def rename_batch_and_send(
        client: Client,
        format_message: Message,
        session: BatchSession,
        final_names: list[str],
    ) -> None:
        user_id = format_message.from_user.id
        chat_id = format_message.chat.id
        total = len(session.files)
        status: Message | None = None
        file_word = "file" if total == 1 else "files"
        try:
            status = await format_message.reply_text(f"Renaming {total} {file_word}...")
        except Exception:
            log.exception("Could not send the batch status for user %s.", user_id)
        board = _ProgressBoard(status, f"Renaming {total} {file_word}...")

        # Start with the first files and keep the rest in a queue.
        work: asyncio.Queue[tuple[int, BatchFile, str]] = asyncio.Queue()
        for index, (batch_file, final_name) in enumerate(
            zip(session.files, final_names), start=1
        ):
            work.put_nowait((index, batch_file, final_name))

        renamed = 0
        failed = 0
        wait_seconds: int | None = None
        workers = min(MAX_ACTIVE_FILES, total)

        async def worker() -> None:
            nonlocal renamed, failed, wait_seconds
            while wait_seconds is None:
                try:
                    index, batch_file, final_name = work.get_nowait()
                except asyncio.QueueEmpty:
                    return
                waiting = work.qsize()
                key = f"file-{index}"
                await board.set_header(
                    f"Renaming file {index} of {total}... ({waiting} in queue)"
                )
                try:
                    source, kind, media = await _load_source(
                        client, session.chat_id, batch_file.message_id
                    )
                    await _download_and_send(
                        client,
                        source,
                        kind,
                        media,
                        final_name,
                        batch_file.original_name,
                        chat_id,
                        board,
                        key,
                        thumbnail_path=thumbs.path_for(user_id),
                    )
                    renamed += 1
                except FloodWait as exc:
                    if wait_seconds is None:
                        wait_seconds = exc.value
                    log.warning(
                        "FloodWait for %s seconds during a batch for user %s.",
                        exc.value,
                        user_id,
                    )
                    return
                except RenameFailed as exc:
                    failed += 1
                    log.info(
                        "Batch file failed for user %s (%s): %s",
                        user_id,
                        batch_file.original_name,
                        exc,
                    )
                except Exception:
                    failed += 1
                    log.exception(
                        "Unexpected error during a batch for user %s (message %s).",
                        user_id,
                        batch_file.message_id,
                    )
                finally:
                    await board.clear(key)

        await asyncio.gather(*(worker() for _ in range(workers)))

        if wait_seconds is not None:
            summary = (
                f"Telegram asked me to wait {wait_seconds} seconds. "
                f"Renamed {renamed} of {total} files. Send /batch again for the rest."
            )
        elif renamed == total:
            summary = f"Renamed {renamed} file{'s' if renamed != 1 else ''}."
        elif renamed == 0:
            summary = "I could not rename the files. Send /batch to try again."
        else:
            summary = (
                f"Renamed {renamed} of {total} files. "
                f"{failed} file{'s' if failed != 1 else ''} failed. "
                "Send /batch to try the failed files again."
            )

        await _replace_status(format_message, status, summary)
        await _delete_messages(client, chat_id, session.prompt_message_id)

    @app.on_message(filters.command(["start", "help"]) & filters.private)
    async def start_or_help(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        command = message.command[0].lower() if message.command else ""
        if command == "start":
            cleared = queue.clear(user_id)
            session = batches.pop(user_id)
            await _delete_messages(
                client,
                message.chat.id,
                *(item.prompt_message_id for item in cleared),
                session.prompt_message_id if session else None,
            )
        await message.reply_text(
            owner_help_text if access.is_owner(user_id) else help_text
        )

    @app.on_message(
        filters.command(["allow", "grant", "deny", "users"]) & filters.private
    )
    async def manage_access(client: Client, message: Message) -> None:
        user = message.from_user
        if user is None or not access.is_owner(user.id):
            await message.reply_text("Only the owner can use this command.")
            return
        command = message.command[0].lower() if message.command else ""
        if command == "users":
            lines = [f"Owner: {access.owner_id}"]
            ids = access.users()
            if ids:
                lines.append(
                    "Users with access: " + ", ".join(str(value) for value in ids)
                )
            else:
                lines.append("No other users have access.")
            await message.reply_text("\n".join(lines))
            return

        targets = message.command[1:]
        if not targets:
            await message.reply_text(
                f"Send a user ID. Example: /{command} 123456789"
            )
            return

        replies: list[str] = []
        for raw in targets:
            try:
                target = int(raw)
            except ValueError:
                replies.append(f"{raw}: not a number.")
                continue
            if target <= 0:
                replies.append(f"{raw}: not a valid user ID.")
            elif access.is_owner(target):
                replies.append("You own the bot. You always have access.")
            elif command in ("allow", "grant"):
                if access.allow(target):
                    replies.append(f"Access given to {target}.")
                else:
                    replies.append(f"{target} already has access.")
            else:
                if access.deny(target):
                    replies.append(f"Access removed from {target}.")
                else:
                    replies.append(f"{target} does not have access.")
        await message.reply_text("\n".join(replies))

    @app.on_message(filters.command(["thumb", "delthumb"]) & filters.private)
    async def manage_thumbnail(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        command = message.command[0].lower() if message.command else ""
        if command == "delthumb":
            if thumbs.remove(user_id):
                await message.reply_text("Thumbnail removed.")
            else:
                await message.reply_text("You have no thumbnail set.")
            return

        photo_message = message
        if getattr(photo_message, "photo", None) is None:
            photo_message = getattr(message, "reply_to_message", None)
        if photo_message is None or getattr(photo_message, "photo", None) is None:
            if thumbs.has(user_id):
                text = "Your thumbnail is set. All renamed files use it."
            else:
                text = "You have no thumbnail set."
            text += (
                "\n\nTo set a thumbnail, send a photo with /thumb as the caption. "
                "Or reply /thumb to a photo.\n"
                "Use a small photo. The file must be 200 KB or less.\n"
                "To remove the thumbnail, send /delthumb."
            )
            await message.reply_text(text)
            return

        with tempfile.TemporaryDirectory(prefix="tg-thumb-") as temp_dir:
            target = os.path.join(temp_dir, "thumb.jpg")
            try:
                downloaded = await client.download_media(
                    photo_message, file_name=target
                )
            except Exception:
                log.exception("Could not download a thumbnail for user %s.", user_id)
                downloaded = None
            size = 0
            if downloaded and os.path.isfile(str(downloaded)):
                size = os.path.getsize(str(downloaded))
            if size == 0:
                await message.reply_text(
                    "I could not download this photo. Send it again."
                )
                return
            if size > MAX_THUMBNAIL_BYTES:
                await message.reply_text(
                    "This photo is too large for a thumbnail. "
                    "Send a smaller photo (200 KB or less)."
                )
                return
            saved = thumbs.save(user_id, str(downloaded))
        if not saved:
            await message.reply_text("I could not save the thumbnail. Try again.")
            return
        await message.reply_text(
            "Thumbnail saved. I will add it to each renamed file.\n"
            "Send /delthumb to remove it."
        )

    @app.on_message(filters.command("batch") & filters.private)
    async def start_batch(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        cleared = queue.clear(user_id)
        previous = batches.pop(user_id)
        await _delete_messages(
            client,
            message.chat.id,
            *(item.prompt_message_id for item in cleared),
            previous.prompt_message_id if previous else None,
        )
        batches.start(user_id, message.chat.id)
        text = _batch_start_text(settings.max_file_size_mb)
        if previous is not None:
            text = "The old batch was cleared.\n\n" + text
        await message.reply_text(text)

    @app.on_message(filters.command("done") & filters.private)
    async def finish_batch(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        session = batches.get(user_id)
        if session is None:
            await message.reply_text("There is no open batch. Send /batch to start one.")
            return
        if session.stage == WAITING_FORMAT:
            await message.reply_text(
                "Send the naming format as text, or send /cancel to stop this batch."
            )
            return
        if not session.files:
            await message.reply_text("Add at least one file first, then send /done.")
            return

        prompt = await message.reply_text(_batch_format_prompt(len(session.files)))
        updated = batches.begin_format(user_id, prompt.id)
        if updated is None:
            await _delete_messages(client, message.chat.id, prompt.id)
            await message.reply_text(
                "This batch has ended. Send /batch to start a new one."
            )

    @app.on_message(filters.command("cancel") & filters.private)
    async def cancel(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        if locks.for_user(user_id).locked() or active_renames.any(user_id):
            await message.reply_text("A rename is in progress. Wait for it to finish.")
            return

        cleared = queue.clear(user_id)
        session = batches.pop(user_id)
        if not cleared and session is None:
            await message.reply_text("Nothing to cancel. Send a file or /batch to start.")
            return

        await _delete_messages(
            client,
            message.chat.id,
            *(item.prompt_message_id for item in cleared),
            session.prompt_message_id if session else None,
        )
        await message.reply_text("Cancelled. Send a file or /batch when you are ready.")

    file_filter = (
        filters.document | filters.video | filters.audio | filters.animation
    ) & filters.private

    @app.on_message(file_filter)
    async def handle_file(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return

        kind, media, original_name = _get_media(message)
        if kind is None or media is None:
            return

        user_id = message.from_user.id
        size = getattr(media, "file_size", None) or 0
        if size > settings.max_file_size_bytes:
            await message.reply_text(
                f"This file is too large. The limit is {settings.max_file_size_mb} MB."
            )
            return
        if not original_name:
            await message.reply_text("This file has no name. I cannot rename it.")
            return

        session = batches.get(user_id)
        if session is not None:
            if session.stage != COLLECTING:
                await message.reply_text(
                    "Send the naming format as text, or send /cancel to stop this batch."
                )
                return
            updated = batches.add_file(
                user_id,
                BatchFile(message_id=message.id, original_name=original_name),
            )
            if updated is None:
                await message.reply_text(
                    "Send the naming format as text, or send /cancel to stop this batch."
                )
                return
            count = len(updated.files)
            await message.reply_text(
                f"Added file {count}: {_short_name(original_name)}\n\n"
                "Send more files, or send /done when you finish."
            )
            return

        # Single file flow: add the file to the queue. Only a few files get a
        # name prompt at the same time. The others wait in the queue.
        queue.add(
            user_id,
            PendingFile(
                chat_id=message.chat.id,
                message_id=message.id,
                prompt_message_id=None,
                original_name=original_name,
            ),
        )
        prompted = await prompt_next_file(client, user_id, message.chat.id)
        if prompted is not None and prompted.message_id == message.id:
            return

        position = len(queue.items(user_id))
        await message.reply_text(
            f"File queued ({position} in queue): {_short_name(original_name)}\n\n"
            f"I rename {MAX_ACTIVE_FILES} files at a time. "
            "I will ask for this file name when a place is free.\n"
            "Send /cancel to stop."
        )

    @app.on_message(
        (filters.photo | filters.sticker | filters.voice | filters.video_note)
        & filters.private
    )
    async def handle_unsupported(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        session = batches.get(user_id)
        if session is not None:
            if session.stage == WAITING_FORMAT:
                text = "Send the naming format as text, or send /cancel to stop this batch."
            else:
                text = "I can only add documents, videos, audio files and animations to the batch."
            await message.reply_text(text)
            return

        text = "I can only rename documents, videos, audio files and animations."
        if queue.has_files(user_id):
            text += " Send the new name for your file, or send /cancel."
        else:
            text += " Send a supported file to start."
        await message.reply_text(text)

    @app.on_message(filters.text & filters.private)
    async def handle_text(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return

        text = message.text or ""
        if text.startswith("/"):
            await message.reply_text("Unknown command. Send /help to see the commands.")
            return

        user_id = message.from_user.id
        session = batches.get(user_id)
        if session is not None:
            async with locks.for_user(user_id):
                session = batches.get(user_id)
                if session is None:
                    await message.reply_text(
                        "This batch has ended. Send /batch to start a new one."
                    )
                    return
                if session.stage == WAITING_FORMAT:
                    try:
                        final_names = build_batch_names(
                            text, [item.original_name for item in session.files]
                        )
                    except InvalidFormat as exc:
                        await message.reply_text(f"{exc} Try again, or send /cancel.")
                        return

                    if batches.pop_if(user_id, session) is None:
                        await message.reply_text(
                            "This batch has ended. Send /batch to start a new one."
                        )
                        return

                    await rename_batch_and_send(client, message, session, final_names)
                    return

                await message.reply_text(
                    "Send the files for this batch, then send /done. "
                    "Use /cancel to stop."
                )
                return

        reply_to = getattr(message, "reply_to_message", None)
        reply_id = getattr(reply_to, "id", None) if reply_to is not None else None
        pending = queue.find_by_prompt(user_id, reply_id)
        if pending is None and reply_id is None:
            pending = queue.oldest_active(user_id)
        if pending is None:
            if queue.has_files(user_id):
                text_out = (
                    "This file has no open name prompt. "
                    "Reply to a name prompt, or send /cancel."
                )
            else:
                text_out = (
                    "Send me a document, video, audio file or animation first. "
                    "Send /help for help."
                )
            await message.reply_text(text_out)
            return

        try:
            final_name = prepare_file_name(text, pending.original_name)
        except InvalidFileName as exc:
            await message.reply_text(f"{exc} Try again, or send /cancel.")
            return

        await rename_and_send(client, message, pending, final_name)

    return app


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        log.debug("Health check: " + format, *args)


def _start_health_server() -> ThreadingHTTPServer | None:
    """Listen on PORT for web hosts that need an open HTTP port."""
    raw_port = os.getenv("PORT", "").strip()
    if not raw_port:
        return None
    try:
        port = int(raw_port)
    except ValueError:
        log.warning("PORT is not a number: %r. Health server is off.", raw_port)
        return None
    if not 1 <= port <= 65535:
        log.warning("PORT is out of range: %s. Health server is off.", port)
        return None

    server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="health", daemon=True)
    thread.start()
    log.info("Health check server is on port %s.", port)
    return server


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("pyrogram").setLevel(logging.WARNING)

    try:
        settings = load_settings()
    except ConfigError as exc:
        raise SystemExit(f"Configuration error: {exc}") from exc

    _use_longer_network_timeouts()
    _start_health_server()
    app = create_app(settings)
    log.info("Starting Telegram auto rename bot...")
    app.run()
