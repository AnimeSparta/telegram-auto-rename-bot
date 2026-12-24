from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from collections import defaultdict

from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from pyrogram.types import ForceReply, Message

from .config import ConfigError, Settings, load_settings
from .filenames import InvalidFileName, prepare_file_name, temp_extension
from .state import PendingFile, PendingStore

log = logging.getLogger(__name__)

SUPPORTED_KINDS = ("animation", "video", "audio", "document")


class RenameFailed(Exception):
    """A rename error whose message is safe to show to the user."""


class _UserLocks:
    def __init__(self) -> None:
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def for_user(self, user_id: int) -> asyncio.Lock:
        return self._locks[user_id]


def _help_text(max_mb: int) -> str:
    return (
        "Send me a file and I will rename it.\n\n"
        "1. Send a document, video, audio file or animation.\n"
        "2. Reply with the new file name.\n"
        "3. I send back a copy with the new name.\n\n"
        "If you do not add an extension, I keep the old one.\n"
        "I keep the caption. The original file stays in the chat.\n\n"
        f"Maximum file size: {max_mb} MB.\n"
        "Use /cancel to stop a rename."
    )


def _get_media(message: Message) -> tuple[str | None, object | None, str]:
    for kind in SUPPORTED_KINDS:
        media = getattr(message, kind, None)
        if media is not None:
            return kind, media, getattr(media, "file_name", None) or ""
    return None, None, ""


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
    store = PendingStore()
    locks = _UserLocks()
    help_text = _help_text(settings.max_file_size_mb)

    async def is_allowed(message: Message) -> bool:
        if not settings.allowed_user_ids:
            return True
        user = message.from_user
        if user is not None and user.id in settings.allowed_user_ids:
            return True
        await message.reply_text("This bot is private. You are not on the allowed list.")
        return False

    async def rename_and_send(
        client: Client,
        name_message: Message,
        pending: PendingFile,
        final_name: str,
    ) -> None:
        user_id = name_message.from_user.id
        chat_id = name_message.chat.id
        status: Message | None = None

        try:
            status = await name_message.reply_text("Renaming your file...")

            # Fetch the message again to get a fresh file reference.
            source = await client.get_messages(pending.chat_id, pending.message_id)
            if not source or getattr(source, "id", None) is None:
                raise RenameFailed("I could not open the saved file. Send it again.")

            kind, media, _ = _get_media(source)
            if kind is None or media is None:
                raise RenameFailed("I could not open the saved file. Send it again.")

            with tempfile.TemporaryDirectory(prefix="tg-rename-") as temp_dir:
                download_path = os.path.join(
                    temp_dir, "source" + temp_extension(pending.original_name)
                )
                downloaded = await client.download_media(source, file_name=download_path)
                if not downloaded or not os.path.isfile(str(downloaded)):
                    raise RenameFailed("The download failed. Send the file again.")

                await status.edit_text("Uploading the renamed file...")

                caption = str(source.caption) if source.caption else ""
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
                    "reply_to_message_id": source.id,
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
        except FloodWait as exc:
            log.warning("FloodWait for %s seconds while renaming a file.", exc.value)
            store.pop_if(user_id, pending)
            await _replace_status(
                name_message,
                status,
                f"Telegram asked me to wait {exc.value} seconds. "
                "Send the file again after that.",
            )
        except RenameFailed as exc:
            log.info("Rename failed for user %s: %s", user_id, exc)
            store.pop_if(user_id, pending)
            await _replace_status(name_message, status, str(exc))
        except Exception:
            log.exception("Unexpected error while renaming a file for user %s", user_id)
            store.pop_if(user_id, pending)
            await _replace_status(
                name_message,
                status,
                "I could not rename this file. Send it again and try once more.",
            )
        else:
            store.pop_if(user_id, pending)
            await _delete_messages(
                client, chat_id, status.id if status else None, pending.prompt_message_id
            )

    @app.on_message(filters.command(["start", "help"]) & filters.private)
    async def start_or_help(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        command = message.command[0].lower() if message.command else ""
        if command == "start":
            store.pop(message.from_user.id)
        await message.reply_text(help_text)

    @app.on_message(filters.command("cancel") & filters.private)
    async def cancel(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        pending = store.pop(message.from_user.id)
        if pending is None:
            await message.reply_text("Nothing to cancel. Send a file to start.")
            return
        await _delete_messages(client, pending.chat_id, pending.prompt_message_id)
        await message.reply_text("Cancelled. Send a file when you are ready.")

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

        # A new file replaces any earlier file that was waiting for a name.
        old = store.pop(user_id)
        if old is not None:
            await _delete_messages(client, old.chat_id, old.prompt_message_id)

        size = getattr(media, "file_size", None) or 0
        if size > settings.max_file_size_bytes:
            await message.reply_text(
                f"This file is too large. The limit is {settings.max_file_size_mb} MB."
            )
            return

        if not original_name:
            await message.reply_text("This file has no name. I cannot rename it.")
            return

        shown_name = " ".join(original_name.split())
        if len(shown_name) > 120:
            shown_name = shown_name[:117] + "..."

        prompt = await message.reply_text(
            f"Current name: {shown_name}\n\n"
            "Reply with the new file name.\n"
            "If you do not add an extension, I keep the old one.\n"
            "Send /cancel to stop.",
            reply_markup=ForceReply(placeholder="New file name"),
        )
        store.set(
            user_id,
            PendingFile(
                chat_id=message.chat.id,
                message_id=message.id,
                prompt_message_id=prompt.id,
                original_name=original_name,
            ),
        )

    @app.on_message(
        (filters.photo | filters.sticker | filters.voice | filters.video_note)
        & filters.private
    )
    async def handle_unsupported(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        text = "I can only rename documents, videos, audio files and animations."
        if store.get(message.from_user.id) is not None:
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
        async with locks.for_user(user_id):
            pending = store.get(user_id)
            if pending is None:
                await message.reply_text(
                    "Send me a document, video, audio file or animation first. "
                    "Send /help for help."
                )
                return

            try:
                final_name = prepare_file_name(text, pending.original_name)
            except InvalidFileName as exc:
                await message.reply_text(f"{exc} Try again, or send /cancel.")
                return

            await rename_and_send(client, message, pending, final_name)

    return app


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

    app = create_app(settings)
    log.info("Starting Telegram auto rename bot...")
    app.run()
