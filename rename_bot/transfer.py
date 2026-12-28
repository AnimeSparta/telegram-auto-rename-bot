"""Download a Telegram file, add metadata tags and send it back."""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile

from pyrogram import Client
from pyrogram.types import Message

from .filenames import caption_for_rename, temp_extension
from .metadata import apply_metadata, expand_metadata, supports_metadata
from .output import resolve_kind
from .ui import (
    _ProgressBoard,
    _database_caption,
    _progress_callback,
    _short_name,
)

log = logging.getLogger(__name__)

SUPPORTED_KINDS = ("animation", "video", "audio", "document")
DOWNLOAD_ATTEMPTS = 3


class RenameFailed(Exception):
    """A rename error whose message is safe to show to the user."""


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
    metadata_tags: dict[str, str] | None = None,
    output_mode: str = "auto",
    database_channel_id: int | str = "",
    user=None,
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

        expanded_tags: dict[str, str] = {}
        if metadata_tags and supports_metadata(original_name):
            expanded_tags = expand_metadata(metadata_tags, final_name)
            if expanded_tags:
                await board.update(
                    key, f"Adding metadata to {shown_name}...", force=True
                )
                applied = await asyncio.to_thread(
                    apply_metadata, str(downloaded), expanded_tags
                )
                if not applied:
                    log.info("Metadata was not added to %s.", original_name)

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

        send_kind = resolve_kind(output_mode, kind, final_name or original_name)
        sent = await _send_file(
            client,
            kind,
            send_kind,
            str(downloaded),
            media,
            expanded_tags,
            common,
        )

        if sent is None:
            raise RenameFailed(
                "Telegram did not accept the file. Send it again and try once more."
            )

        if database_channel_id:
            await _log_to_database(
                client,
                database_channel_id,
                chat_id,
                sent.id,
                _database_caption(
                    final_name,
                    original_name,
                    user,
                    send_kind,
                    getattr(media, "file_size", 0) or 0,
                ),
            )


async def _send_file(
    client: Client,
    source_kind: str,
    send_kind: str,
    path: str,
    media: object,
    tags: dict[str, str],
    common: dict,
) -> object:
    """Send the renamed file with the chosen Telegram file type.

    When a user changes a file to media and Telegram rejects it, send it as
    a document instead.
    """
    if send_kind == "document":
        return await client.send_document(document=path, **common)
    if send_kind == "video":
        try:
            return await client.send_video(
                video=path,
                duration=getattr(media, "duration", 0) or 0,
                width=getattr(media, "width", 0) or 0,
                height=getattr(media, "height", 0) or 0,
                supports_streaming=True,
                **common,
            )
        except Exception:
            if source_kind != "document":
                raise
            log.warning(
                "Could not send %s as a video. Sending it as a document.",
                common.get("file_name"),
            )
            return await client.send_document(document=path, **common)
    if send_kind == "audio":
        try:
            return await client.send_audio(
                audio=path,
                duration=getattr(media, "duration", 0) or 0,
                performer=tags.get("artist") or getattr(media, "performer", None),
                title=tags.get("title") or getattr(media, "title", None),
                **common,
            )
        except Exception:
            if source_kind != "document":
                raise
            log.warning(
                "Could not send %s as an audio file. Sending it as a document.",
                common.get("file_name"),
            )
            return await client.send_document(document=path, **common)
    try:
        return await client.send_animation(
            animation=path,
            duration=getattr(media, "duration", 0) or 0,
            width=getattr(media, "width", 0) or 0,
            height=getattr(media, "height", 0) or 0,
            **common,
        )
    except Exception:
        if source_kind != "document":
            raise
        log.warning(
            "Could not send %s as an animation. Sending it as a document.",
            common.get("file_name"),
        )
        return await client.send_document(document=path, **common)


async def _log_to_database(
    client: Client,
    database_channel_id: int | str,
    source_chat_id: int,
    message_id: int,
    caption: str,
) -> None:
    """Copy a renamed file to the database channel. Never fail the rename."""
    try:
        await client.copy_message(
            chat_id=database_channel_id,
            from_chat_id=source_chat_id,
            message_id=message_id,
            caption=caption,
        )
        return
    except Exception:
        log.warning(
            "Could not copy a renamed file to the database channel.",
            exc_info=True,
        )
    try:
        await client.forward_messages(
            database_channel_id, source_chat_id, message_id
        )
        await client.send_message(database_channel_id, caption)
    except Exception:
        log.warning(
            "Could not forward a renamed file to the database channel.",
            exc_info=True,
        )
