"""Message handlers and rename flows for the bot."""
from __future__ import annotations

import asyncio
import logging
from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from pyrogram.types import ForceReply, Message

from .access import AccessStore
from .batch import InvalidFormat, build_batch_names
from .config import ConfigError, Settings, load_settings
from .filenames import InvalidFileName, prepare_file_name
from .metadata import MetadataStore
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
from .thumbnails import ThumbnailStore
from .transfer import (
    RenameFailed,
    _download_and_send,
    _get_media,
    _load_source,
)
from .ui import (
    _ProgressBoard,
    _delete_messages,
    _help_text,
    _replace_status,
    _short_name,
    _single_prompt_text,
)

log = logging.getLogger(__name__)


def register_rename_flows(
    app: Client,
    *,
    settings: Settings,
    access: AccessStore,
    thumbs: ThumbnailStore,
    metadata: MetadataStore,
    outputs,
    queue: PendingQueue,
    batches: BatchStore,
    locks,
    active_renames,
    is_allowed,
):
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
                    metadata_tags=metadata.tags_for(user_id),
                    output_mode=outputs.mode_for(user_id),
                    database_channel_id=settings.database_channel_id,
                    user=name_message.from_user,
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
                        metadata_tags=metadata.tags_for(user_id),
                        output_mode=outputs.mode_for(user_id),
                        database_channel_id=settings.database_channel_id,
                        user=format_message.from_user,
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

    # Commands start with "/". Leave them for the command handlers, which
    # are added after these message handlers.
    @app.on_message(filters.text & filters.private & ~filters.regex(r"^/"))
    async def handle_text(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return

        text = message.text or ""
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

    return rename_batch_and_send
