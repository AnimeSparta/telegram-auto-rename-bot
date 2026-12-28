"""Command handlers for help, access, thumbnails, metadata and batches."""
from __future__ import annotations

import logging
import os
import tempfile

from pyrogram import Client, filters
from pyrogram.types import Message

from .access import AccessStore
from .menu import MenuSettings, filetype_text, send_home
from .metadata import InvalidMetadata, MetadataStore, parse_metadata_text
from .output import normalize_mode
from .shortener import (
    VPLINK_API_URL,
    AccessPassStore,
    ShortenerStore,
    VerifyTokenStore,
    access_granted_text,
    parse_verify_payload,
    shortener_status_text,
)
from .state import WAITING_FORMAT, BatchStore, PendingQueue
from .thumbnails import MAX_THUMBNAIL_BYTES, ThumbnailStore
from .ui import (
    _batch_format_prompt,
    _batch_start_text,
    _delete_messages,
    _metadata_status_text,
    _short_name,
)

log = logging.getLogger(__name__)


def register_command_handlers(
    app: Client,
    *,
    access: AccessStore,
    thumbs: ThumbnailStore,
    metadata: MetadataStore,
    outputs,
    queue: PendingQueue,
    batches: BatchStore,
    active_renames,
    locks,
    settings,
    menu: MenuSettings,
    shortener_store: ShortenerStore,
    passes: AccessPassStore,
    tokens: VerifyTokenStore,
    help_text: str,
    owner_help_text: str,
    is_allowed,
    rename_batch_and_send,
) -> None:
    @app.on_message(filters.command(["start", "help"]) & filters.private)
    async def start_or_help(client: Client, message: Message) -> None:
        command = message.command[0].lower() if message.command else ""
        payload = message.command[1] if len(message.command) > 1 else ""
        user_id = message.from_user.id if message.from_user is not None else 0
        granted_expiry: float | None = None
        shortener = shortener_store.current()

        # A short link opens /start with a one-time token.
        token = parse_verify_payload(payload) if command == "start" else ""
        if token and shortener.enabled:
            if not tokens.consume(token, user_id):
                if passes.active(user_id):
                    await message.reply_text("Your access is already active.")
                else:
                    await message.reply_text(
                        "This access link is used or expired. "
                        "Send /start to get a new link."
                    )
                    await is_allowed(message)
                return
            granted_expiry = passes.grant(user_id, shortener.hours)

        if not await is_allowed(message):
            return
        if command == "start":
            cleared = queue.clear(user_id)
            session = batches.pop(user_id)
            await _delete_messages(
                client,
                message.chat.id,
                *(item.prompt_message_id for item in cleared),
                session.prompt_message_id if session else None,
            )
            if granted_expiry is not None:
                await message.reply_text(
                    access_granted_text(shortener, granted_expiry)
                )
            await send_home(client, message, menu, settings.max_file_size_mb)
            return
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

    @app.on_message(
        filters.command(["shortener", "setshortener", "delshortener"])
        & filters.private
    )
    async def manage_shortener(client: Client, message: Message) -> None:
        user = message.from_user
        if user is None or not access.is_owner(user.id):
            await message.reply_text("Only the owner can use this command.")
            return
        command = message.command[0].lower() if message.command else ""
        if command == "shortener":
            await message.reply_text(
                shortener_status_text(
                    shortener_store.current(), saved=shortener_store.is_saved
                )
            )
            return
        if command == "delshortener":
            shortener_store.disable()
            tokens.clear_links()
            await message.reply_text(
                "Shortener removed. The short link is off now.\n"
                "Only the owner and granted users can use the bot.\n"
                "Send /setshortener to turn it on again."
            )
            return

        args = message.command[1:]
        if not args:
            await message.reply_text(
                "Send a shortener link and API key.\n"
                "Example: /setshortener vplink YOUR_API_KEY\n"
                "Or: /setshortener https://example.com/api?api={key}&url={url} "
                "YOUR_API_KEY"
            )
            return
        first = args[0]
        api_key = args[1] if len(args) > 1 else ""
        if first.lower() == "vplink":
            api_url = VPLINK_API_URL
        else:
            api_url = first
            if not api_url.startswith(("http://", "https://")):
                await message.reply_text(
                    "The shortener link must start with http:// or https://.\n"
                    "Example: /setshortener vplink YOUR_API_KEY"
                )
                return
        if "{url}" not in api_url:
            separator = "&" if "?" in api_url else "?"
            api_url = f"{api_url}{separator}url={{url}}"
        if "{key}" in api_url and not api_key:
            await message.reply_text(
                "This shortener needs an API key. Send it after the link "
                "in the same message.\n"
                f"Example: /setshortener {api_url} YOUR_API_KEY"
            )
            return
        saved = shortener_store.set(api_url, api_key)
        tokens.clear_links()
        await message.reply_text(shortener_status_text(saved, saved=True))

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

    @app.on_message(
        filters.command(["meta", "metadata", "delmeta"]) & filters.private
    )
    async def manage_metadata(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        command = message.command[0].lower() if message.command else ""
        if command == "delmeta":
            if metadata.clear(user_id):
                await message.reply_text(
                    "Metadata removed. Renamed files no longer get tags."
                )
            else:
                await message.reply_text("You have no metadata tags set.")
            return

        text = message.text or ""
        parts = text.split(None, 1)
        raw = parts[1] if len(parts) > 1 else ""
        if not raw.strip():
            await message.reply_text(_metadata_status_text(metadata.tags_for(user_id)))
            return
        try:
            changes = parse_metadata_text(raw)
        except InvalidMetadata as exc:
            await message.reply_text(str(exc))
            return
        saved = metadata.update(user_id, changes)
        await message.reply_text(_metadata_status_text(saved, saved=True))

    @app.on_message(filters.command("filetype") & filters.private)
    async def manage_filetype(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        user_id = message.from_user.id
        args = message.command[1:]
        if args:
            mode = normalize_mode(args[0])
            if mode is None:
                await message.reply_text(
                    "Send auto, file or media.\n"
                    "Examples: /filetype file, /filetype media, /filetype auto"
                )
                return
            outputs.set(user_id, mode)
        text = filetype_text(outputs.mode_for(user_id))
        if args:
            text = "File type saved.\n\n" + text
        await message.reply_text(text)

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

    @app.on_message(filters.regex(r"^/") & filters.private)
    async def unknown_command(client: Client, message: Message) -> None:
        if not await is_allowed(message):
            return
        await message.reply_text("Unknown command. Send /help to see the commands.")
