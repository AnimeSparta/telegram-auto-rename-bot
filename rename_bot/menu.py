"""Start screen, user settings screen and inline menu buttons."""
from __future__ import annotations

import html
import logging
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .metadata import METADATA_FIELDS

if TYPE_CHECKING:
    from pyrogram import Client
    from pyrogram.types import CallbackQuery, Message

log = logging.getLogger(__name__)

DEFAULT_TITLE = "Auto Rename Bot"
DEFAULT_DESCRIPTION = (
    "An all-in-one file rename bot with metadata and fast processing. "
    "Rename videos, audio files and documents your way."
)
DEFAULT_FEATURES = (
    "Custom metadata and file naming",
    "Video, audio and document support",
    "Thumbnail and caption support",
    "Batch rename with episode numbers",
)


@dataclass(frozen=True)
class MenuSettings:
    """Texts and links for the /start menu. Set them in the environment."""

    photo: str = ""
    title: str = DEFAULT_TITLE
    description: str = DEFAULT_DESCRIPTION
    features: tuple[str, ...] = DEFAULT_FEATURES
    maintainer: str = ""
    updates_url: str = ""
    support_url: str = ""
    about_url: str = ""
    developer_url: str = ""
    sequence_url: str = ""
    donate_url: str = ""


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _split_features(raw: str) -> tuple[str, ...]:
    text = raw.replace("|", "\n")
    parts = [line.strip(" -•\t") for line in text.splitlines()]
    cleaned = tuple(part for part in parts if part)
    return cleaned or DEFAULT_FEATURES


def _link(url: str) -> str:
    value = url.strip()
    if value.startswith("@") and len(value) > 1:
        return f"https://t.me/{value[1:]}"
    if value.startswith(("http://", "https://", "tg://")):
        return value
    return ""


def load_menu_settings() -> MenuSettings:
    """Read the menu texts and links from the environment."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        pass
    else:
        load_dotenv()

    raw_features = _env("BOT_FEATURES")
    return MenuSettings(
        photo=_env("BOT_PHOTO"),
        title=_env("BOT_TITLE") or DEFAULT_TITLE,
        description=_env("BOT_DESCRIPTION") or DEFAULT_DESCRIPTION,
        features=_split_features(raw_features) if raw_features else DEFAULT_FEATURES,
        maintainer=_env("MAINTAINER"),
        updates_url=_env("UPDATES_URL"),
        support_url=_env("SUPPORT_URL"),
        about_url=_env("ABOUT_URL"),
        developer_url=_env("DEVELOPER_URL"),
        sequence_url=_env("SEQUENCE_URL"),
        donate_url=_env("DONATE_URL"),
    )


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def home_text(menu: MenuSettings, user, max_mb: int) -> str:
    """Build the main /start caption."""
    lines = [f"<b>{_esc(menu.title)}</b>"]
    if menu.description:
        lines.extend(["", _esc(menu.description)])

    blocks: list[str] = []
    if menu.features:
        body = "\n".join(f"• {_esc(item)}" for item in menu.features)
        blocks.append(f"<b>KEY FEATURES</b>\n{body}")

    name = (getattr(user, "first_name", "") or "").strip() if user else ""
    user_id = getattr(user, "id", "") if user else ""
    user_lines: list[str] = []
    if name:
        user_lines.append(f"User: {_esc(name)}")
    user_lines.append(f"ID: {user_id}")
    user_lines.append(f"Max file size: {max_mb} MB")
    blocks.append("<b>USER INFO</b>\n" + "\n".join(user_lines))

    if menu.maintainer:
        blocks.append(f"<b>MAINTAINED BY</b>\n{_esc(menu.maintainer)}")

    blocks.append("Send a file to rename it. Tap User Settings for tools.")

    for block in blocks:
        lines.extend(["", f"<blockquote>{block}</blockquote>"])
    return "\n".join(lines)


def settings_text(menu: MenuSettings) -> str:
    """Build the User Settings caption with the command list."""
    commands = (
        "<b>HELP &amp; COMMANDS</b>\n"
        "• <code>/batch</code> — Setup auto rename template\n"
        "• <code>/done</code> — Send the naming format\n"
        "• <code>/thumb</code> — Set your thumbnail\n"
        "• <code>/filetype</code> — Send files as a file or as media\n"
        "• <code>/metadata</code> — Configure video/audio metadata\n"
        "• <code>/help</code> — Full help"
    )
    sequence = (
        "<b>FOR SEQUENCE EXPERIENCE</b>\n"
        "Send many files with <code>/batch</code> and use "
        "<code>{episode}</code> in the format. "
        "Example: <code>My Show S01E{episode:02}</code>"
    )
    hint = "Tap a button below to set up your tools."
    return (
        f"<blockquote>{commands}</blockquote>\n\n"
        f"<blockquote>{sequence}</blockquote>\n\n"
        f"<blockquote>{hint}</blockquote>"
    )


def about_text(menu: MenuSettings, max_mb: int) -> str:
    lines = [f"<b>{_esc(menu.title)}</b>"]
    if menu.description:
        lines.extend(["", _esc(menu.description)])
    if menu.features:
        lines.append("")
        lines.append("<b>KEY FEATURES</b>")
        lines.extend(f"• {_esc(item)}" for item in menu.features)
    lines.extend(["", f"Max file size: {max_mb} MB"])
    if menu.maintainer:
        lines.append(f"Maintained by: {_esc(menu.maintainer)}")
    return "\n".join(lines)


def format_text() -> str:
    return (
        "<b>AUTO RENAME FORMAT</b>\n\n"
        "Single file:\n"
        "1. Send a document, video, audio file or animation.\n"
        "2. Reply with the new file name.\n"
        "3. I send the file back with the new name, your thumbnail, "
        "caption and metadata.\n\n"
        "Batch:\n"
        "1. Send /batch and send your files.\n"
        "2. Send /done, then send the format.\n"
        "3. Use {episode} or {ep} for the episode number.\n"
        "Example: My Show S01E{episode:02}\n\n"
        "Send /help for all commands."
    )


def thumb_text(has_thumbnail: bool) -> str:
    if has_thumbnail:
        status = "Your thumbnail is set."
    else:
        status = "You have no thumbnail set."
    return (
        f"<b>THUMBNAIL</b>\n\n"
        f"{status}\n\n"
        "Send a photo with /thumb as the caption. Or reply /thumb to a photo.\n"
        "The photo must be 200 KB or less.\n"
        "I add the thumbnail to each file I rename.\n"
        "Send /delthumb to remove it."
    )


def caption_text() -> str:
    return (
        "<b>CAPTION</b>\n\n"
        "I change the caption to the new file name.\n"
        "If the caption shows the old file name, I replace it there.\n"
        "If the file has no caption, I keep it without a caption."
    )


def filetype_text(mode: str) -> str:
    from .output import MODE_AUTO, MODE_DOCUMENT, MODE_MEDIA

    names = {
        MODE_AUTO: "Auto (keep the type you send)",
        MODE_DOCUMENT: "File (document)",
        MODE_MEDIA: "Media (video or audio)",
    }
    current = names.get(mode, names[MODE_AUTO])
    return (
        "<b>FILE TYPE</b>\n\n"
        f"Current setting: {current}\n\n"
        "Auto - I keep the type you send. A video stays a video. "
        "A file stays a file.\n"
        "File - I send every renamed file as a file (document).\n"
        "Media - I send a file with a video or audio extension as media, "
        "so you can play it in Telegram.\n\n"
        "If Telegram cannot play a file as media, I send it as a file.\n"
        "Tap a button below to change the setting, or send "
        "<code>/filetype auto</code>, <code>/filetype file</code> "
        "or <code>/filetype media</code>."
    )


def filetype_keyboard():
    from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    from .output import MODE_AUTO, MODE_DOCUMENT, MODE_MEDIA

    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Auto", callback_data=f"menu:filetype:{MODE_AUTO}"),
                InlineKeyboardButton(
                    "File", callback_data=f"menu:filetype:{MODE_DOCUMENT}"
                ),
                InlineKeyboardButton(
                    "Media", callback_data=f"menu:filetype:{MODE_MEDIA}"
                ),
            ],
            [
                InlineKeyboardButton("Back", callback_data="menu:settings"),
                InlineKeyboardButton("Home", callback_data="menu:home"),
            ],
        ]
    )


def meta_text(tags: dict[str, str]) -> str:
    lines = ["<b>METADATA</b>", ""]
    if tags:
        lines.append("Your metadata tags:")
        for key in METADATA_FIELDS:
            if key in tags:
                lines.append(f"{key}: {_esc(tags[key])}")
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
            "Send /delmeta to remove all tags.",
        ]
    )
    return "\n".join(lines)


def sequence_text() -> str:
    return (
        "<b>SEQUENCE</b>\n\n"
        "Send many files with /batch.\n"
        "Use {episode} in the format. I read the episode number "
        "from each file name.\n"
        "Example: My Show S01E{episode:02}"
    )


def donate_text(menu: MenuSettings) -> str:
    text = "<b>DONATE</b>\n\nSupport the bot and its owner."
    if menu.maintainer:
        text += f"\n{_esc(menu.maintainer)}"
    return text


def link_missing_text(title: str, menu: MenuSettings) -> str:
    lines = [f"<b>{_esc(title)}</b>", "", "No link is set for this button yet."]
    if menu.maintainer:
        lines.append(f"Contact: {_esc(menu.maintainer)}")
    lines.append("Send /help to see the commands.")
    return "\n".join(lines)


def _link_button(label: str, url: str, data: str):
    from pyrogram.types import InlineKeyboardButton

    link = _link(url)
    if link:
        return InlineKeyboardButton(label, url=link)
    return InlineKeyboardButton(label, callback_data=data)


def home_keyboard(menu: MenuSettings):
    from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard = [
        [InlineKeyboardButton("User Settings", callback_data="menu:settings")],
        [
            _link_button("Updates", menu.updates_url, "menu:updates"),
            _link_button("Support", menu.support_url, "menu:support"),
        ],
        [
            _link_button("About", menu.about_url, "menu:about"),
            _link_button("Developer", menu.developer_url, "menu:developer"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def settings_keyboard(menu: MenuSettings):
    from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    keyboard = [
        [InlineKeyboardButton("Auto Rename Format", callback_data="menu:format")],
        [
            InlineKeyboardButton("Thumbnail", callback_data="menu:thumb"),
            InlineKeyboardButton("Caption", callback_data="menu:caption"),
        ],
        [
            InlineKeyboardButton("File Type", callback_data="menu:filetype"),
            InlineKeyboardButton("Metadata", callback_data="menu:meta"),
        ],
        [
            _link_button("Donate", menu.donate_url, "menu:donate"),
            _link_button("Sequence", menu.sequence_url, "menu:sequence"),
        ],
        [InlineKeyboardButton("Home", callback_data="menu:home")],
    ]
    return InlineKeyboardMarkup(keyboard)


async def send_home(
    client: "Client", message: "Message", menu: MenuSettings, max_mb: int
) -> None:
    """Send the /start screen. Use the photo when it is set."""
    from pyrogram.enums import ParseMode

    text = home_text(menu, message.from_user, max_mb)
    markup = home_keyboard(menu)
    if menu.photo:
        try:
            await message.reply_photo(
                menu.photo,
                caption=text,
                reply_markup=markup,
                parse_mode=ParseMode.HTML,
            )
            return
        except Exception:
            log.warning(
                "Could not send the menu photo. Sending text only.", exc_info=True
            )
    await message.reply_text(
        text, reply_markup=markup, parse_mode=ParseMode.HTML
    )


def register_menu_handlers(
    app: "Client",
    *,
    menu: MenuSettings,
    access,
    thumbs,
    metadata,
    outputs,
    max_mb: int,
    has_access=None,
) -> None:
    from pyrogram import filters
    from pyrogram.enums import ParseMode
    from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    home_only = InlineKeyboardMarkup(
        [[InlineKeyboardButton("Home", callback_data="menu:home")]]
    )

    def back_keyboard(back_to: str = "menu:settings"):
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Back", callback_data=back_to),
                    InlineKeyboardButton("Home", callback_data="menu:home"),
                ]
            ]
        )

    async def _show(client, callback, text: str, markup, photo: str) -> None:
        message = callback.message
        if message is not None:
            try:
                if getattr(message, "photo", None) is not None:
                    await message.edit_caption(
                        caption=text,
                        reply_markup=markup,
                        parse_mode=ParseMode.HTML,
                    )
                else:
                    await message.edit_text(
                        text,
                        reply_markup=markup,
                        parse_mode=ParseMode.HTML,
                    )
                return
            except Exception as exc:
                if "not modified" in str(exc).lower():
                    return
                log.debug("Could not edit the menu message.", exc_info=True)
        chat = getattr(message, "chat", None) if message is not None else None
        chat_id = getattr(chat, "id", None)
        if chat_id is None:
            return
        if photo:
            await client.send_photo(
                chat_id,
                photo,
                caption=text,
                reply_markup=markup,
                parse_mode=ParseMode.HTML,
            )
        else:
            await client.send_message(
                chat_id,
                text,
                reply_markup=markup,
                parse_mode=ParseMode.HTML,
            )

    @app.on_callback_query(filters.regex(r"^menu:"))
    async def handle_menu(client: "Client", callback: "CallbackQuery") -> None:
        user = callback.from_user
        allowed = (
            has_access(user.id)
            if user is not None and has_access is not None
            else user is not None and access.is_allowed(user.id)
        )
        if user is None or not allowed:
            await callback.answer("This bot is private.", show_alert=True)
            return
        await callback.answer()

        data = callback.data or "menu:home"
        screen = data.partition(":")[2] or "home"
        photo = menu.photo

        if screen == "settings":
            text, markup = settings_text(menu), settings_keyboard(menu)
        elif screen == "about":
            text, markup = about_text(menu, max_mb), home_only
        elif screen == "format":
            text, markup = format_text(), back_keyboard()
        elif screen == "thumb":
            text = thumb_text(thumbs.has(user.id))
            markup = back_keyboard()
        elif screen == "caption":
            text, markup = caption_text(), back_keyboard()
        elif screen.startswith("filetype"):
            _, _, choice = data.partition(":filetype")
            choice = choice.lstrip(":")
            if choice:
                from .output import normalize_mode

                mode = normalize_mode(choice)
                if mode is not None:
                    outputs.set(user.id, mode)
            text = filetype_text(outputs.mode_for(user.id))
            markup = filetype_keyboard()
        elif screen == "meta":
            text = meta_text(metadata.tags_for(user.id))
            markup = back_keyboard()
        elif screen == "sequence":
            text, markup = sequence_text(), back_keyboard()
        elif screen == "donate":
            text, markup = donate_text(menu), back_keyboard()
        elif screen in ("updates", "support", "developer"):
            titles = {
                "updates": "UPDATES",
                "support": "SUPPORT",
                "developer": "DEVELOPER",
            }
            text = link_missing_text(titles[screen], menu)
            markup = home_only
        else:
            text = home_text(menu, user, max_mb)
            markup = home_keyboard(menu)

        try:
            await _show(client, callback, text, markup, photo)
        except Exception:
            log.warning("Could not show the menu screen.", exc_info=True)
